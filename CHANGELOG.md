# Changelog

All notable changes to FastMDXplora are documented in this file.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) ·
Versioning: [SemVer 2.0.0](https://semver.org/spec/v2.0.0.html)

## [Unreleased]

### Changed

- A mean is given no error where the run was somewhere else just before the frames
  averaged. For a series that changes state once or twice those frames begin just
  after a change, and their error was many times too small: of two-state runs that
  form one state twice, about a third were given one, always wrong; now about 6%. A
  run that reaches its state late, by a jump or by a climb over a third or more of the
  run, can lose its error as well, since one run cannot tell the two apart; runs from
  different starting structures can. Registered before it was counted, and counted on two
  sets (`preregistration/stopping-calibration.md`, "A fifth remedy"). A study
  analyzed before keeps what its record says until it is analyzed again.

### Fixed

- A hosted GUI's Run refuses a study that names a file outside the workspace
  (a structure, a ligand, a trajectory, a file an analysis or PLUMED reads,
  an earlier study to start from or carry on), in words that say where the
  file must be, and begins no folder; Check it says the same. It was handed
  to the run, which read whatever the machine held.
- A file with a residue's hydrogens apart from it (after a TER): the sequence
  strip showed each residue twice.
- A study opened in another window: its name showed over the study left for a
  few seconds on Analysis, Report and Files, and its runs compared and report
  date could stay. The pages say it is being read.
- The comparison of a sweep reads the runs at each value together where a sweep of
  seeds gives several. It set one run of the lowest value against one of the highest,
  so two equal sets of three runs could be reported as a change of many times its
  error, and a real change missed. The error of each end now comes from how far
  apart its runs lie, widened for a few runs, or from their own errors where those are
  larger; none is given where a run did not determine its mean. A table gives the mean
  at each value, and the trend figure joins these means, with each run's behind them.
  Sweeps of one run for each value read as before.
- The comparison plots the total surface (SASA). Its section was a heading alone.
- A protein is measured whole whatever force field named its residues. GROMACS's
  LYSH, CYSH, HISA, HISB and HIS1 and CHARMM's ASPP, GLUP, LSN and the like were
  left out of `protein`, with no word (two LYSH: a radius of gyration of 1.217 nm
  for 1.265), and CHARMM's calcium, CAL, was counted in it. A residue in a PDB or
  GRO file named HISD, HISE, HISH, CYS2, ASH, GLH, LYN, CYM or SEP had no bonds, so
  its hydrogens gave no hydrogen bond (15.6 for 18.0) and its torsions were left
  out: the bonds that are missing are now made from the residue's own kind. Two
  chains that a file gives as one, as every GRO file does, are told apart by the ends
  they have: in different copies of the box, they could be measured apart (a radius of
  gyration of 1.452 nm for 1.106), and they had one end-to-end distance. A trajectory
  whose hydrogens were not written
  is no longer given 0 hydrogen bonds: the count is left out, with a warning, and
  refused where it is asked for; one whose ligand alone has none is warned of. None
  of these names is taken for a ligand any more (LYSH, HISB and CAL were, by the
  dashboard and by a bias on a ligand), and their rings and charges are looked for
  in interactions. A study prepared here changes only where its topology gives two
  chains as one: each now has its own end-to-end distance.
- A trajectory that looks fitted onto a reference before it is given is analyzed without its
  box, which a fit does not turn. Its chains and its ligand were moved by that box and torn
  apart, so that a radius of gyration came out at 0.56 nm for 0.47. One fitted while a
  molecule was broken or lay in another copy of the box is refused, and one that may have
  been fitted onto another structure is warned of, in the report too. A fit onto a part
  of a molecule cannot always be told from a short run.
- A study of several runs that was stopped in production, then moved or renamed, resumes: a
  run that names the study's shared system or its window's seed by the old
  path finds it in the study.
- `fastmdx report --rerun` on a study of several runs no longer counts a run
  killed during its analysis as "ok": it is said unfinished, and `fastmdx
  resume` analyzes it.
- A study opened in another window or by an AI app while this one was
  reading: an answer read before it was shown on the study after it, its
  title, results and log with it, until the next read, and the notice could
  name the study left.
- The Viewer on a file that writes a chain's molecules apart (2HHB, 1HHO):
  picking or selecting some ligands named, marked or showed another atom,
  and on a file that writes a residue's atoms in two places the sequence
  strip selected others with them.
- New study, Run refused: the status said "Checks pass" beside the refusal
  until the form was checked again, which takes seconds on a slow machine.
- A clone that was never installed gives its version as `0.0.0+unknown-version`. It said
  0.1.0, and a study run from it recorded that.
- A shared study that was extended, or killed and resumed, opens at the length
  it ran. A share now carries each checkpoint's record (not the checkpoint).
- A stopped run of a moved study is run again in the system it began with,
  also where it stopped before its production and where another study has
  since been made under the old name. Where the two cannot be told apart, it
  is refused.
- An umbrella study whose windows did not all simulate one system says so: the terminal, the
  report and the Agent name the windows whose number of atoms is another, and the command
  that runs them again in the study's own. Their free energy was given with no word.
- A window run again with `--rerun-window` shares the system that its study prepared,
  also after the study was analyzed again. Moved, with another study made at its old
  place, it took that one's.
- Two copies of FastMDXplora that were never installed, with no commit and no
  version known, are no longer taken for the same code on another machine.
- A copy of a biased run's own frames kept outside its study's folder is reweighted,
  thinned or without its water too: its frames say whose they are. 2.6.1
  reweighted any file. What is not the run's, or cannot be told, is not, and the
  warning says what to give.
- A structure whose chain holds a residue that setup refuses (a phosphoserine that no
  setting decides on, one written after its chain, a chromophore) is refused by
  `--dry-run`, **Check it** and before a run is sent, in setup's words, where PDBFixer
  is installed. The check passed it, and setup refused it within a second. Where
  mutations are asked for as well, it is still left to setup.
- The report of a run killed in production, or before it, says in its Summary that
  production was cut short, how much of it was kept, and that `fastmdx resume` carries
  it on; so it does of one whose resume was killed too. It read as if the run had
  ended, and "What would support it" gave a Config that extends it.
- The figure of an umbrella study over an arc of a torsion that crosses 180 degrees
  plots the arc in one piece, each window's line on it. What lay past 180 degrees was
  plotted at the other end of the axis, and its windows off the curve.
- The Analysis page's table of runs, the Compare page and the Agent read the runs at
  one setting of a sweep of seeds as the written comparison does. Each set one run
  against another on the errors the two estimated for themselves, and said "resolved"
  of a difference that repeats of the same run show too. Two repeats at one setting
  are set against the spread of the runs there, by the Agent too, and where a run did
  not determine its mean its setting is not judged. A run alone at its setting takes
  the spread of its system's others in the written comparison as well, whatever is
  swept.
- Two entries of a study that give one structure, prepared two ways, are two systems.
  Swept over seeds, their runs were taken for replicas of one another.
- Words of the reports that contradicted the line beside them. A yes under
  equilibrated is said to be of that observable alone where the potential energy has
  a trend; a bias is named only in the report of a biased run; replicas' errors that
  are too tight are not said to be mended by a spread that is no error yet; a surface
  refused for one or two reasons is not told of three, nor of a longer run for want of
  its COLVAR file; a wall has its unit; and an
  analysis whose bias could not be undone is printed as skipped, not ok.
- Salt bridges and cation-pi contacts are looked for with the two ends of a protein's
  chain as well: the first nitrogen where it is an ammonium, the last carboxylate
  where it is one. They were left out, with no word. So are those between chains in
  the Viewer.
- One trajectory file whose own times go back, or skip, is warned of, and the report
  says so: two runs written into one file, a part of a run there twice, or frames
  missing. Its time axis folded back on itself, and its correlation times and errors,
  counted in frames, went by with no word. The frames that `--first` and `--last` take
  are what is judged, and one frame in hundreds is not worth a word. A biased run's
  frames are weighted at the times the file gives.
- A binding mode has transition probabilities only where it was left ten times or
  more, and to another mode only where it went there ten times or more; the rest is
  given together. Ten changes in the whole run were enough, so a mode seen in one frame
  had a probability of 1, and most of the others rested on one change. The report says
  for how many modes, and no longer names counts that `options.json` does not hold.
- A nucleic acid has its bonds, whatever force field named it. No nucleotide was bonded to
  the next, in one prepared here too, so in a box not much larger a strand was torn apart
  as it was made whole (a radius of gyration of 1.285 nm for 1.036). In a PDB or GRO file
  AMBER's first and last nucleotides (DA5, RA3), CHARMM's ADE and modified ones had few
  bonds or none, and the 2'-hydroxyl of CHARMM's RNA a wrong one, so hydrogen bonds were
  missed (14.1 for 20.2). The primed atoms of a GRO file (C1', O5') had no mass and no
  element. `nucleic` selects CHARMM's names as well, and is read on Python 3.10 too, whose
  MDTraj does not have it. Where `protein` finds nothing in a nucleic acid, the refusal
  says so.
- LSN, TYM and QLN are a protein's residue only where their atoms are one's, and ADE a
  nucleotide's only with its sugar or phosphate: each is a ligand's name too. A ligand of
  the first three was counted in `protein`, and a bound adenine was called A and could not
  be named as the ligand.
- Where a trajectory has no hydrogens, that hydrogen bonds are left out is said once, not
  twice, not at all where other analyses are asked for, and in the report too.
- A chlorine or a bromine of a GRO file is one. MDTraj reads CL1 there as carbon and BR1 as
  boron, so a ligand's halogen bonds were missed with no word. Sodium was read as nitrogen,
  chloride as carbon, and magnesium and zinc had no mass: a selection that holds the ions
  had another radius of gyration (1.108 nm for 1.190) and more hydrogen bonds, or no
  surface at all. Likewise where the atoms of a PDB file with no elements are misplaced in
  their columns. A file that gives its elements is read as it says.
- A ligand's charged group counts once in salt bridges and cation-pi contacts. An
  amidinium, a carboxylate or a phosphate was counted as the group and again for each
  of its atoms that carries a formal charge, wherever the ligand was not the first
  molecule in the file: one contact of benzamidine and an aspartate had two rows, one
  of a phosphate and a lysine three, and there were more binding modes than there
  should be. A residue's occupancy was hardly too high for an amidinium, and by up to
  a factor of six for a phosphate, a sulfate or a sulfonate beside an arginine. Each of
  these is one group over all its oxygens now. Analyze such a study again.
- A structure given as `~/protein.pdb` is read from the home folder when it is run, as
  the check before a run read it. A hosted GUI's file picker writes paths so.
- The report of a run killed in production gives the settings its Config asked for, and
  judges its energy and its temperature by the length it ran and the target it had. It
  said that none of them was recorded. The convergence of a study whose
  pieces are not joined says that it is of the first one alone.
- On a hosted GUI, Check refuses an output folder outside the workspace, as Run does, and
  takes a report title that starts with a slash for words, not for a file.
- The comparison of a study's runs no longer says that their settings differ where one run
  only does not list the image check, which every plan has.
- `fastmdx analyze --ligand-resname BEN`, and `analysis.ligand_resname` in a config, name the
  ligand of a trajectory of your own. The flag was in the documentation and refused each time.
  A name that the trajectory does not hold is refused, with those that it does.
- A ligand whose name starts with a digit (1N1, 7VF), as many of the Protein Data Bank's do, is
  found. Its own analyses failed, and the radius of gyration, the surface and the other
  analyses of the solute left it out without a word. Analyze such a study again.
- A selection that names such a residue without quotes (`resname 1N1`) is refused before a
  run, with what to write (`resname '1N1'`). MDTraj reads the name as a number and matches
  nothing, and a run could bias or hold the rest of such a selection alone. `fastmdx select`,
  the Viewer and the Agent say the same.
- PCA takes the `random_state` that its record gives. On a large trajectory two runs of the
  same frames could differ in the last digits.
- `fastmdx analyze --rerun` and `report --rerun` of a study that named no analyses exit 0
  where one that the study had planned by itself cannot be made. They exited 1.

## [2.6.2] - 2026-12-31

This release corrects cases where 2.6.1 ran, recorded or reported something
other than what was asked for. No setting's default changed.
`docs/upgrading.md` says which studies made by 2.6.1 to run, analyze or report
again, and `scripts/check_261.py` finds most of them in a folder. Reweighted
averages and the surface of a metadynamics run change when a study is analyzed
again, and so does an umbrella's free energy, in its zero and where its
windows' temperature was given for one system. A run at constant pressure does
not follow the same run of 2.6.1 step by step, since the barostat has a seed
of its own.

### Added

- The Agent knows where you are on three more pages, as where to look and
  never as what is so (`current_view`). On the Analysis page, the section
  being read and the analysis it is of, whose record is read first. In the
  Config Builder, the step in view, the setting last worked on, the
  study-wide settings changed from their defaults (the first twenty and how
  many in all, as typed) and whether the form holds changes not in a Config
  downloaded, launched or opened in this window; the setting is read from
  the config schema (its default, choices, bounds and help), and the file
  open in the reader is read as on any page. In the Viewer, **Ask about...**
  on the canvas opens the Agent beside it with the residues chosen named in
  its box, and each is found in the topology the study's analyses read as
  the Viewer's panel finds a residue clicked (the selection that picks it
  alone, and its atoms), or said why not; a selection typed is checked there
  too. The three digests of what is sent are set again; every recorded
  verdict replays as recorded.

### Changed

- The Methods of a report say what biased a run, read from the PLUMED input
  that ran and not from the settings asked for: the variable with its atoms;
  a hill's height, width and pace, the bias factor, the walls and the funnel;
  a pull's path and spring; where a window was held and how firmly; the PLUMED
  version; and how the surface and the reweighted averages were made. Input a
  study wrote itself is named and not interpreted. An umbrella study's own
  report has a Methods section: each window's centre, spring and production,
  what was discarded, how the windows were joined and how the error was made.
- The Methods say which point mutations were made, which of the frames written
  were analysed and from what time, the minimizer with where it stops, and
  whether each step of a restraint's release lasted equally long. A mutated protein was
  described as the deposited one.
- The Methods give the definitions behind the means (what RMSD is fitted on,
  the surface area's probe, the hydrogen bond's criterion, a native contact),
  how many of each ion the system holds, that velocities were drawn after the
  minimization, CHARMM36's water by name, and the papers of the force field,
  water, PME, integrator and OpenMM where they are known.
- A comparison of runs says when a setting they differ in was recorded and
  never used (a metadynamics `height` before 2.6.2), instead of listing it as
  a difference.
- `pmf.json` holds how many of each window's values are in the curve
  (`values_per_window`).

- An interaction's occupancy is given an error from 10 formations seen, not
  2: how long a contact stays, and stays away, is known only from the times
  it did. Counted over the registered set of 24,000 synthetic contacts, the
  errors this takes away (a contact seen to form 2 to 9 times) held the true
  occupancy in 74% of runs where they claim 95%, and in the thinnest kind
  counted, a contact present half the time and forming five times, in 34% of
  99. The errors that remain hold it in 93%, from 89%. A contact seen to form
  5 times is still well sampled and still gives its fraction, without an
  error.

- Every place that prints an error read from one run says what such an error
  is: it sees the motions the run repeats many times over, little of any
  slower than a fiftieth of it, and nothing of a state the run did not
  visit; runs from different starts show those. It is said in the report,
  its slides and Methods, the GUI's report page, record answer and
  dashboard, the comparison of runs and the guidance AI apps read, wherever
  an error is shown. The correlation time is summed until the series first
  appears to forget itself, so a motion the run repeats only a few times is
  lost in the noise of that sum and the error read past it is too small:
  with a fifth of the variance in one slower mode, under fast noise of
  inefficiency 10 frames, the 95% interval of the errors given holds the
  truth in 90% where that mode's correlation time is a fiftieth of the run,
  80% at a twentieth and 61% at a tenth. A check that reads a run's four
  slowest motions was registered, counted on both sets and **not adopted**:
  it made errors that miss the truth fewer, but it took the error of a start
  ten spreads away relaxing over a tenth of the run, as an RMSD often does,
  in 56.5% of runs, where 96% of those errors were fair
  (`preregistration/stopping-calibration.md`, the fourth remedy, with the
  counts and the decision). So no mean, no mean's error and no verdict on a
  mean changes, and `MEAN_RULES` stays 5.

- The check, in New study, a Config, `--dry-run`, `check_study` and `fastmdx explore`,
  refuses a structure's file whose ligand setup refuses as it starts: one with no
  chemistry given for it, or a supplied one named for no residue there. It said
  "Checks pass" and the run failed within a second.
- `analyze()` called on its own from Python with no trajectory to read, or a mistyped
  one, is refused, as `explore()` refuses it. It returned "ok" having read nothing.
  **This stops a script that ran.**
- `options=` or `study_options=` given beside `config=` or `config_data=`, to
  `FastMDXplora(...)` or to `explore()`, is refused. It was left out without a word: a
  study given 310 K there ran at its config's 300 K. **This stops scripts that ran**, none
  of which used what they gave. `include_phase=` and `exclude_phase=` given to
  `FastMDXplora(...)` beside a config are used, as documented; every phase of the config
  ran.
- The GUI answers only the launch whose key it was given. Each launch makes
  a key and prints its address once with it (`/?key=...`); `fastmdx gui`
  opens that address. The first request trades the key for a cookie named
  for the launch and the address bar shows the bare address; a script sends
  the key in the `X-FastMDX-Key` header. Every other request, from any
  account or program, is refused with a page saying to open the printed
  address, which is also saved for your account alone in
  `gui-keys/<machine>-<port>.url` in your settings folder until the GUI
  stops: two GUIs on two nodes with one home folder each have their own. Over
  SSH, or in a remote editor's terminal, no browser is opened and the address
  to open is said, with the port to forward. On a
  shared machine another account was answered in full on loopback. A
  bookmark of the bare address shows that page after the browser closes:
  open the printed address again. Hosted, the proxy's secret stays the trust
  and no key is made. A study's own HTML document no longer loads scripts and
  styles it names beside it in the study (shown in a sandbox, it sends no
  cookie); the study's images, a report's figures among them, it still shows,
  by a ticket in its address good for those alone.
- The Agent's mode is shown by its name alone (Seeker, Ranger) under the
  composer, in the settings menu, on the Settings page and in the status bar;
  what it is and does ("built-in, assisted" and its note) is said under the
  choice, on the Settings page and on hover.
- Settings marks the words found in the settings its search shows.
- `fastmdx agent model` removes the saved key when `-` is typed for it; there
  was no way but deleting `model.json`. Its closing lines say what was saved
  and where the key will come from in sentences of their own, say when no key
  is saved and the environment variable is not set either (it said "will be
  read at call time" with a tick), and name the address whose key is removed
  when a compatible server's choice is replaced. "Key read from" says
  "the saved file" or the variable in the environment, or that there is
  neither.
- Anthropic has no AI model written in, as OpenAI has none:
  `claude-sonnet-4-6` was offered, and preselected on the Agent page,
  wherever Anthropic's list could not be read, and would go stale as `gpt-5`
  did. The newest `claude-sonnet` Anthropic lists for the key is offered;
  where none can be read the reason is said and the name is typed.

### Fixed

- The Viewer no longer shows the selection string of the residue selected
  before, while the new one is read, once several are selected or after a
  Shift or Ctrl click in the structure: it could be copied as the string of
  what is selected.
- A new conversation begun just as a run starts, with New or from the
  sidebar, stays new, in the run's study. The conversation that had started
  the run could come back over it a moment later, and Send could stay waiting
  until the page was reloaded.
- A side panel opened by its keyboard shortcut stays open when the study's first
  status arrives after it (on a slow machine it shut), and one opened by the
  shortcut or from the status bar stays open when its run finishes.
- The barrier of an umbrella study over an arc of a torsion that crosses 180 degrees
  is read among its windows. It was read over the rest of the turn. An older `pmf.json`
  is read so as well.
- A part of a metadynamics run, cut to a file of its own, is no longer reweighted with
  the hills of another part: its frames are timed from the file's first, so a second
  half was weighted by the bias of the first. The frames are compared with the run's own,
  by the atoms both hold, and what does not match or cannot be checked is not reweighted.
  A study whose other file 2.6.1 reweighted without looking no longer shows those
  averages, and says to analyse it again.
- The report says so where the frames analysed are from outside a study whose own run was
  biased. Only the terminal did.
- The report of a study whose first piece was stopped before its record gives the
  settings a later piece recorded, where it said that none were.
- A potential energy that trends is no longer put down to the integration: every
  stage has a thermostat, so energy lost by it does not show there.
- The report no longer lists as missing a water model that its own Methods name, and
  a refused barrier is said by what it rises, not called the highest peak.
- The report of a metadynamics run or a pull says of its frames' own means that they
  are the biased trajectory's, in the summary, the convergence table, each analysis
  and the slides. They stood as plain results, one with an error bar, beside a
  reweighted value that contradicted them; and a reweighted mean on less than one
  independent sample was given as the equilibrium average.
- The Methods say rightly which states metadynamics empties: once it has built up, a
  deep state is visited less than at equilibrium. They said the reverse (2.6.1 too).
- The Methods of a pull say where the system went, not only where the restraint was
  moved to: a pull may leave the system where it was, its work in the spring.
- A trajectory from elsewhere, analysed in the folder of a metadynamics study, is no
  longer reweighted with that study's hills.
- The report offers no extension of a run that cannot be carried on. The block it
  printed for a metadynamics run was refused when it was used.
- The free energy of an umbrella study is zero at its lowest bin among the windows;
  W(r), which is what is plotted along a distance, does not move. Taken over the whole grid it was
  sometimes the end bin, which one extreme sample puts low, and the whole curve
  stood up to 15 kJ/mol too high (2.6.1 too). Differences along the curve, its
  barrier and a binding free energy were right. What lies beyond the outermost
  windows is plotted faint, as it was along a distance. An older study's figure
  and data file are put right when it is analysed again; its `pmf.json` when it is
  recombined.
- A temperature in Celsius (25), a cutoff or a padding in angstrom (10) and a
  timestep in ps (0.002) are said before the run, with the value to set. They
  passed with no word, in the GUI's form and with `--dry-run`.
- Runs of a swept two-variable bias are named by the setting that differs
  (`variables[1].sigma=0.2`), not by the whole pair.
- `coordination_number` with `cutoff: rdf` and no first minimum to read has a
  refusal of its own that says what to give; it was coded as a quantity that does
  not vary.
- The report says of the CPU platform on several threads, as of GPUs, that a run
  given its seed need not repeat step for step.
- Reweighted averages of a metadynamics run with a wall or a funnel are no longer
  headed "equilibrium" where one acted: the weights take away the bias of the
  hills alone. The report says how many frames were past each wall.
- A stopping rule with two or more of its parts left out is refused once, with
  all of them and a rule that is accepted; each was refused alone.
- A stopping rule over `pair_distance` or `coordination_number` is refused where
  `analysis.include` does not list it. They are run only where they are listed,
  so the study simulated and then had nothing to judge.
- The time between the frames of a DCD of your own can be given
  (`analysis.saving_interval_ps`, `--saving-interval-ps`), as the warning about
  it asks; no setting took it, so its figures were plotted against frame number.
- `analyze --trajectory` with no topology says to give `--topology`. It looked for
  one in a study that was not there, and named no step. A Config that names no
  topology reads a PDB file of the same name beside the trajectory.
- The report of a trajectory from elsewhere says who gave the time between its
  frames, gives a frame's time by the file's own clock, and does not offer to
  extend a run that was not made there. A trajectory from elsewhere analysed in a
  study's folder was read at that study's saving interval.
- Advice on a study's setup and equilibration is given before it is prepared
  or simulated, and not again at each `report` and `analyze`. An extension of a
  membrane study is no longer told that its 0 ns of NPT equilibration is short.
  The report of a membrane study says, under "To check in this study", where
  its equilibration was short or its lipid is below its main transition.
- Runs of a study that swept whole blocks (`metadynamics`) are named in the
  comparison's legends and table by what differs between the blocks, not by
  each block whole. A setting that no run used (`height`, accepted up to 2.6.1
  in place of `height_kjmol`) is marked so.
- A metadynamics surface made by an earlier version is summed again from the
  run's `HILLS` when the study is analysed, and the report says so, with how
  far it moved. It stayed as it was made (each hill a whole Gaussian, or
  without the last ones) beside averages reweighted with the hills as PLUMED
  lays them. The run's own record is left; the new one is
  `analysis/metadynamics_surface_summed_again.json`. `fastmdx report` alone
  names such a surface and the command.
- What a residue is bonded to, by distance, says whether it is the chain's or
  a ligand, wherever in the file it is written. A phosphoserine in a chain was
  warned of as "looks like a ligand", with its SDF asked for. A chromophore
  that no LINK record named was simulated as a free ligand beside a chain with
  a hole; it is refused, by name, and so is a ligand's file given for it. A
  covalent inhibitor without a LINK record is refused as one with it is. SAH,
  or a free D amino acid, was read as part of the protein and removed with
  nothing asked; it is treated as a ligand. An amide cap (NH2) is a cap.
- A phosphoserine or another modified residue written after its chain (some
  programs write every HETATM last) is refused, with what to move. It was
  removed as a heterogen, and the chain simulated with a hole there.
- A preparation stopped because a residue lacks atoms, hydrogens or bonds says
  so, by name, and what to give instead: "SEP (chain A, residue 3) holds no
  hydrogens". It said that the force field had no parameters, though it did;
  under CHARMM it named the ends of the chain, which are not at fault there.
- The offset c(t) of a reweighted metadynamics run is taken after each hill,
  and a frame has the value for the hills laid before it. It was taken at 200
  times and read on the line between them, though it steps at each hill: in
  two small runs up to 1.4 kJ/mol from what it was at a frame, and weights at
  0.6 to 1.4 times what they should be, most where the hills are high. Its two
  integrals now run over exactly the variable's range (a circle's two ends
  were counted as two points, a few hundredths of a kJ/mol) on a grid that
  follows the hills' width, up to 20,000 points. Reweighted averages change
  when a study is analysed again; the free energy surface does not, being made
  from the hills.
- A frame saved at the step a hill is laid no longer counts that hill as felt.
  A trajectory's clock is in single precision, and with a hill every 100, 200
  or 300 steps of 2 fs up to 40% of such frames in a run of 10 to 40 ns read a
  little after their own hill, with a weight up to 3.3 times too high in a
  small run. The default of 500 steps of 2 fs was not affected.
- Reweighted averages take the biased variable from each frame. Where frames
  were saved between PLUMED's rows of `COLVAR`, theirs was read on the straight
  line between two, on a torsion 0.4 rad off on average and up to 3 where it
  crossed ±pi. Averages of such a run change when it is analysed again; where
  every frame has a row they agree to the digits printed. A variable that cannot
  be computed from the frames is still read between the rows, and the averages
  say so and why.
- The Methods name the force field that a ligand was built with. A ligand
  built with `ligand_forcefield: gaff-2.11` was said to be OpenFF's.
- `count_multiplier` applies to hydrogen bonds counted by Wernet-Nilsson too.
  It was logged and recorded there, and the count was not multiplied.
- A run stopped before its record and carried on, whose next piece was stopped
  as well, has its pressure in the Methods. Reading ended at the first piece
  with a record, which had left the pressure empty.
- Biasing `ligand_rmsd` runs. PLUMED was given the whole system as the
  variable's reference, and refuses a file of more than one chain, so
  metadynamics stopped when its bias went on, after equilibration, and a pull
  or a window with it. The run now writes `ligand_rmsd_reference.pdb`: the
  protein's alpha carbons to fit on and the ligand's heavy atoms to measure, as
  the ligand RMSD analysis has it. The ligand is followed where the periodic
  box parts it from the protein. A system with fewer than three alpha carbons
  is refused. No earlier result is affected, since none of these runs finished.
- A steered pull along `q` runs. It was refused for want of a reference
  structure, which the run had.

- A study whose setup removed a modified residue from a chain is told so on
  `report`, `analyze` and an extension (there before it simulates), in the
  report's Methods and in the comparison of several runs. 2.6.1 did this to a
  phosphoserine, listed among the heterogens it removed, and to a
  selenomethionine, not named at all, and never said that a chain had lost a
  residue. The residues on either side were bonded to each other, so what ran
  is a deletion variant with its backbone pulled together; or a standard
  residue was built there from the sequence, away from the structure's
  coordinates. Which of them, what the results in hand are worth and what
  mends it are said. A structure given as `setup.fixed_pdb` is not judged.
- An umbrella window that was stopped and carried on, or extended, counts whole
  in the free energy. Each piece writes its own `COLVAR` and only the first was
  read, so a window killed a tenth of the way and resumed to its end counted
  for that tenth, with no word of it. 2.6.1 refused to carry such a window on;
  the fault is in development versions since. A free energy made by one of
  them, with a `segment-` folder in a window, is made again by `fastmdx
  resume`, which simulates nothing. A piece that was killed is read to its last
  checkpoint, and a last line cut short is not read as a value. A cone's wall
  and the checks of a binding free energy's reference read every piece too,
  the latter also where `save_selection: all` was set, which skipped them. An
  extended window says that the study's free energy does not hold the new piece
  yet and what adds it.
- An umbrella's windows begin where the pull put them in a study that names
  its prepared system (`simulation.setup_from`, or `prepared_from`), as the
  guide advises for `umbrella.seed_from`. The starts were made and none was
  used: every window began from the one prepared structure. 2.6.1 has the
  fault. Recombined again, by `fastmdx resume` too, such a study says which
  windows began so, on the console, in `pmf.json` and in its comparison. Run
  them again with `--rerun-window`; the pull is run again only if it was cut
  short. Windows that stayed at their centres are no evidence that it did no
  harm: they can have been held in the wrong state of something slower. A
  record of such a study that names each window's own start, as its report
  made again writes it, is read as naming the system they share.
- `simulation.setup_from` in an umbrella study can name a study that named
  another's prepared system in its turn, as it could in a plain one.
- An umbrella swept over several values (temperatures, seeds, anything) is
  refused before it runs. Every value ran the whole set of windows, and the
  study gave one free energy, made of the last value's windows alone, with no
  word of it. Each value is now a study of its own. A study begun before
  finishes its runs and gives no free energy; one saved by an earlier version
  is withheld by the comparison, the GUI, the Agent and `analyze`, with the
  reason, and `docs/studies.md` recombines each value's from its runs (made
  by 2.5.7 or later). 2.6.1 has the fault.
- An umbrella's windows are recombined at the temperature they ran at where a
  sweep of one value gave it: 2.6.1 used the study's.
- With one system, an umbrella study reads that system's own `simulation`
  block as the study's. An umbrella there passed every check as one run and
  stopped once setup had run; beside a `setup_from` there another system was
  prepared; and the pull that seeds the windows ran at the study's
  temperature, not theirs. The pull's price and its GPU are read from the
  windows' settings too.
- **A data deposit made on the Files page no longer names your home folder or
  your computer.** They are replaced by placeholders, as in a shared study,
  your tags and notes are left out, and `SHA256SUMS` is of the files as
  deposited. A file that cannot be given without them is left out, and the
  page and the deposit's README say so. A deposit written before may name
  them: write it again before you publish it.
- A study named by a relative folder (`--output study`), analyzed and then moved, is
  shared without the folder it ran in, which its analyses' record named.
- **The report's `project_bundle.zip` no longer carries what is yours alone.**
  It held your conversations with the Agent, your tags and private note, the
  record of the process that ran the study, and your user name, home folder
  and computer's name. It leaves out what `--share` leaves out, by one list,
  and says paths and names as `--share` does. A path outside your home and
  the study (`/scratch/<name>/input.pdb`) is still written in full, in both.
  To send a study, use `--share`.
  **A bundle made before still holds them:** write the report again
  (`fastmdx report --output STUDY --rerun`) before sending it. The old one is
  then in the study's `previous/`, which is not to be sent either.
- A shared study could still name you where a name is written another way (your
  user name with a dot in the report's text, a folder with `&` in the
  dashboard) and in a PyMOL script. `--share-all` put the report's PDF and
  slides in as they were, with your home folder in the PDF's text and links.
- An unpacked bundle can be analysed at once on another computer. It was
  refused for an hour, as a study still running on the first.
- An extension killed as its piece starts is run again as it was asked by
  `fastmdx resume`. It was dropped without a word.
- Extending a study opened from a share said it may not have reached
  production. It now says the share left the checkpoint out, and that
  `--share-all` keeps it.

- **A study extended before can be extended again once it is moved or renamed.**
  Where one of its pieces had been killed and carried on, the next extension
  was simulated whole and then not joined: "2 different sets of settings". The
  pieces a study holds are now compared before anything is run.
- A study of several runs, one of them extended or carried on, can be shared
  once it is moved ("has no topology beside it to be read with").
- Pieces of one prepared system that ran at different temperatures, pressures
  or timesteps are refused as one trajectory, before more is run. They were
  joined without a word where the odd one had ended, and reported at the first
  one's temperature.
- A study whose first run was killed is carried on at the temperature its
  checkpoint was written at, where its record says another.
- Running a study's `resolved_config.yml` from another folder, or from a shared
  study, is refused where its structure is not found; the refusal now says
  where the study holds it.
- A run killed and then analysed is said interrupted, in the list of runs and on its
  page. It was said running, for a day.
- `fastmdx analyze` or `report` on a study whose run is still going leaves that run's
  process record. It took it away, and `fastmdx resume` then started a second run
  beside the first.
- The report's page says "None" for the production of a run that never started, with
  the length planned beside it; the length planned was the figure.
- New study: the status goes on past a first line that ends in a colon; the enhanced
  sampling pressed is the card marked; Region highlights gives an example that can be
  read (it said "[object Object]").
- "What would fix it" for a ligand with no chemistry names the ligand and the two
  settings, and a study of setup alone is no longer priced at 2 ns of production.
- A finished study with a health warning says "Completed, with a warning". It said
  "Running, with a warning", hours after it had ended.
- A finished study whose extension was refused, or failed, before its run began is
  said completed, with why the extension did not start among its warnings. It said
  "Failed" beside results that are whole; an extension 2.6.1 refused of a study made
  with `setup_from` left it so. An extension that ran and failed is still a failure.
- A finished study whose extension was killed as it started says "Interrupted", and
  that it can be carried on. It said "Completed", with nothing of the extension.
- `setup()`, `simulate()`, `analyze()` and `report()` called on their own from Python
  write the study's Manifest, its `resolved_config.yml` and its end, as `explore()` does.
  Such a study read "Running" for good, its bundle held no Config to run it again from,
  and one stopped in `simulate()` and then analysed could not be resumed. Each prints
  its heading and time. `setup()` or `simulate()` run again in a study saves what it replaces,
  and what was written from that, in `previous/`, as `--rerun` does; `analyze()` adds to
  the analyses there and saves the report. They were written over, with the later phases
  left as if they were of the new run.
- A study run a phase at a time shows its setup, analysis and report done in the GUI's
  stages and on its page; they were shown skipped. One only prepared, or whose setup
  failed, no longer reads "A trajectory analysed".
- `fastmdx report --rerun` and `analyze --rerun` on a study of several runs no
  longer record as "ok" a run whose simulation failed, was killed or never
  began, or say "Batch complete". The study is said as it stands, with what
  would fix it. The report asked for is written, and the command exits 0.
- `fastmdx analyze` and `report` on a study of several runs that is still running are
  refused. A report was written into each run not started, which then failed: its
  folder "already holds output from report".
- The Methods of a replica name the quantities averaged from the start its replicas
  share. Where only some were, all were said to be.
- `fastmdx resume`, and `fastmdx explore` extending a study, exit 1 where an
  analysis the study's config named failed, as `fastmdx explore` does of a
  study run whole. They said so and exited 0, which a job script took for
  success. A run too short for an analysis is no failure, and a config that
  names every default analysis counts as one that names none.
  `analyses_failed` in `resume --json` names them.
- **A study stopped a second time names the study to resume.** The message
  named the folder of the piece it was stopped in
  (`fastmdx resume STUDY/segment-001`), and that command made a study inside
  the piece, whose analyses and report left out what ran before it, and exited
  0. A piece of a study is no longer resumed or extended alone: the refusal
  names its study. A study resumed so before still holds every piece:
  `fastmdx resume STUDY` carries it on whole, simulating again what ran inside
  the piece.
- A Config whose phase list, block, `systems` or `sweep` is something else
  (`include_phase: 5`, `analysis: 5`, `systems: 5`) is refused with the
  setting's name. Some ended in a traceback, and `remote send` sent some on.
- An umbrella seeded from a pull is refused before the study starts where its
  coordinate is neither `ligand_distance` nor `distance`, or it does not name
  the ligand and the site. It was refused after the whole pull, or, where
  they were named on another coordinate, took its starts by the wrong one.
- A queued study whose setup, simulation or stopping rule's round failed or
  was stopped is recorded as failed, and the segments waiting on it are not
  run. It was recorded as done, and the next segment started from the
  unfinished one. A study stopped before those finish also stops the
  worker, which went on to the next.
- Two workers on one queue no longer take the same job. Where both looked at
  once, each ran it, into one folder.
- In a queued study split into segments, a segment the budget refused left
  the ones after it blocked, and a worker polling the queue waited for them
  without end. They are now abandoned, as after any other refusal. A queue
  already stuck so, or left by a worker stopped as it recorded a segment,
  is cleared when work is next taken from it.
- A study started from a checkpoint keeps it in its `resolved_config.yml` when
  its report or its analyses are run again. The checkpoint was taken out, so
  a rerun of that config started another run.
- The comparison report of a study of several runs names the runs that did not
  complete, and says how many of a setting's values the runs compared hold.
  It said "2 successful runs over `platform` (2 values)" where one platform
  had failed.
- A run killed in its simulation or its analysis is not compared as one that
  completed, though it was analyzed or its report written since.
- A study killed twice writes its report, and `fastmdx resume` carries it on.
  The Config of its second piece was read as the piece, the report ended in
  "Not a directory", and a resume after it could refuse the study.
- A stage as long in steps in one study's Config as in ns in another's is not
  listed as a setting that differs. A run carried on by `fastmdx resume` has
  its length in ns, and was said to differ from the others of its study.
- The report's check of the potential energy's trend is not passed beside a
  slope over its limit. Where a run is too short to tell that slope from the
  energy's fluctuations the check says so, as neither passed nor failed.
- The slides no longer give a timestep for a run whose integrator chose its
  own.
- The methods section and the slides give the pressure of a study that was
  stopped and carried on, and the methods the membrane barostat that held
  it. The run stopped before recording either, and neither was said (a run
  killed before it wrote its record still says neither). Nor was
  a pressure asked for in atmospheres, in a record older than the one kept
  of the pressure used.
- A study stopped before its end and not carried on no longer reads as run to
  it. The report's summary, the methods and the slides give the production it
  kept. Where it kept none they say so and give no protocol as run. They gave
  the length planned, and a run that never started read as a finished one.
- The slides give the production of a study run in several pieces over all of
  them, not the first alone, and the padding of the box built where setup
  enlarged the one asked for.
- A study whose box setup enlarged to fit the cutoff is prepared the same
  again from its `resolved_config.yml`: the same box, with its water and ions
  in the same places. The padding was recorded a little under the one used,
  and the attempt at the smaller box had used up random numbers. The ions of
  an enlarged box are therefore placed elsewhere than an earlier version put
  them under the same `setup.random_seed`.
- A run started from a checkpoint without a seed is no longer said to draw its
  starting velocities: they are the checkpoint's.
- Each run's barostat has a seed of its own, worked out from
  `simulation.random_seed` (drawn where none is given), recorded as
  `resolved.barostat_seed` and said in the methods section. OpenMM keeps one
  stream of random numbers for its barostats, and joining a running
  simulation left it at the same place in every process: replicas with
  different seeds, each run in a process of its own, began with the same
  volume moves. A run that starts from a checkpoint is seeded from its seed
  and the checkpoint, so two seeds from one checkpoint differ, and a study
  carried on does not repeat its first piece's moves. A run at constant
  pressure repeated with the seed of an earlier version has other volume
  moves than it had.
- The Agent answers about a study whose path is longer than 500 characters.
  The page cut the path short, and the message was refused as about another
  study.
- What the Agent's AI model was sent is kept whole again: the prompt had
  grown past the 64,000 characters kept of one text (now 128,000), and a
  study in a long path had the middle of its prompt left out.
- A page of the GUI shown again on Back opens its own study again. A status
  asked before the page was left and answered after it came back was taken as
  the server's, and the page went over to the study open elsewhere.
- `simulation.random_seed: 0` ran differently every time while the record
  said it would repeat. OpenMM reads 0 as a request to choose a seed rather
  than as one, so a seed is drawn, recorded and said, as setup's own is: a
  sweep over `[0, 1, 2]` now runs three studies each of which repeats, and a
  study killed before its record was written again gives back the seed its
  run drew rather than the 0 it was asked with. A bilayer's packing under
  `setup.random_seed: 0` is seeded too, and so are the dynamics that
  relieve clashes in the repair, which were the parts of a preparation that
  a seed of 0 left to chance. An umbrella study's first window was seeded
  with 0 where the study gave no seed at all, so its velocities were drawn
  afresh while every other window's were seeded; every window now takes a
  seed counted off the study's, round the range rather than past its end
  (a seed at the top of it plus an index was past what OpenMM takes, and
  stopped a study at its second window). A seed is a whole number in
  OpenMM's range, so a negative one and one past 2147483647 are refused
  where they used to be passed on.

- An analysis setting is read when the config is read, not when the analysis
  phase starts after the simulation. `sasa.probe_radius: 1.4` is the water
  probe in angstrom and in nm it rolls a probe ten times the size of the
  molecule, giving a mean surface of 54.8 nm squared against 7.7, and
  nothing was said; `hbonds.distance_cutoff: 3.5` counted 12.3 bonds against
  1.3; `cluster.n_clusters: abc` stopped a study after its simulation had
  run. Each is refused by name with its unit and the value people usually
  give, and every analysis's own reading of its settings (a mode it does not
  have, a companion it needs) now happens while the config file is read. A
  setting the run supplies for itself, such as a ligand's residue name, is
  not asked for there. A record of a study that already ran with such a
  value is read, reported on and resumed where nothing is left to run;
  running its analyses again is refused, by whichever command, a resume and
  an extension included, since they would give numbers under a setting the
  study never used. The value is corrected in the study's record, or, where
  the study sweeps it, in a copy of the record run in a new folder.

- A biased setting whose value would stop the run, or quietly change what it
  does, is refused where the file is read, and a record of a study that ran
  with one is read as the run read it rather than refused.
  `height_kjmol: -2` laid hills of
  -2.2 kJ/mol, digging the bias into the state the system was already in
  until the run blew up, with the height named nowhere; `bias_factor: 0.5`,
  `pace_steps: 0` and `sigma: abc` stopped where PLUMED was written, in
  PLUMED's or Python's words, naming no setting; `pace_steps: 2.7` ran at 2
  and was recorded as 2.7. Each is now refused by name, with what the setting
  does and which side of its bound it must be on, inside `walls`, `funnel`
  and a variable of a two-variable block as well, and a wall with no room
  between its bounds (a torsion's may wrap) and a funnel half-angle at or
  past pi/2 with it. A number written as text (`1e4`) is still a number,
  because the planner reads it with `float()`. A hand-written `plumed`
  block is held to `enabled` and `script`, so `input:` beside an `enabled:
  true` no longer runs an unbiased study; a script with no `enabled` either
  way is refused, and `enabled: false` beside one is a choice and kept.
  Reading a record takes such a value out of what would run again and says
  so, and the report names a pace that was recorded as 2.7 and laid hills
  every 2 steps. Simulating more of the study refuses instead: an unbiased
  control with `height_kjmol: 0` would otherwise come back biased at the
  method's default with nothing saying so. One whose production is done is
  resumed for its analyses and report, and of several runs only those still
  to simulate are refused. New study's check of such a record says so too, and
  a steered block with no `to` is refused at the check, not after setup.

- A metadynamics or steered setting the block does not have is refused where
  the file is read, as an umbrella setting already was. `height: 2.0` was
  accepted, never used, and then written into `simulation_parameters.json`,
  `resolved_config.yml` and the report as though it had been, while PLUMED
  was given the default 1.2: a paper written from that report states a number
  no run simulated. The names people write for a setting that exists under
  another (`height`, `pace`, `biasfactor`, `kappa`) are named in the refusal
  with the setting they meant. A record of a study that already ran is still
  read and reported on. A metadynamics block with no `sigma` is refused in
  the same place; it used to pass the dry run and stop after setup had done
  its work. A setting given one level out is named where it belongs, since
  its spelling is right and its place is not: `upper: 2.0` beside the
  variable did nothing and belongs inside `walls`. The settings inside
  `walls` and `funnel` are held to their own lists for the same reason.
  `variables`, which a two-variable block has always carried, and the
  settings each variable's own definition takes (`q_cutoff`, `q_beta`,
  `q_lambda`, `q_min_seq_separation`, `coordination_r0`) were missing from
  the list of accepted settings and are now in it; a test reads the lists
  off what the planners read, rather than trusting a list kept by hand.
  A study run before this that carries such a setting is read, reported on,
  analysed and carried on as before: the setting is left out of what is run
  again, said in the study's log, and the report now names it as recorded by
  a release that accepted it and used by no run. What is taken out is the
  setting itself, never what holds it, and an umbrella block in a record is
  read the same way. A block being built up in
  the Config Builder, or a config opened there for editing, is not asked for
  its hill width; a study about to run is.

- A residue the chain carries on past on both sides that no force field here
  describes and that PDBFixer cannot replace (a chromophore, a modified residue
  the file declares nothing about) is refused by name, with the ways on and
  what each needs. It was removed, and the study simulated a protein with a
  hole in its chain. A glycan, however many sugars it holds, and a covalent
  ligand hanging off a side chain are removed and reported as before, and so is
  anything `heterogens: auto` has already decided on.
- Replacing a modification that carries a charge or a cofactor (a phosphate, a
  carbamate, pyridoxal phosphate) is refused where the study has not said what
  to do: `setup.replace_nonstandard_residues` decides it either way, and the
  record then carries the answer. A selenomethionine and an oxidised cysteine
  are replaced with a warning, as before.
- `setup.replace_nonstandard_residues: false` is refused where the removal
  would then take the residue anyway and leave a hole in the chain; it is kept
  only beside `setup.keep_heterogens: true`.
- **A modified residue of a chain is replaced where it is.** Where a structure
  had no ion to keep, setup removed selenomethionine, phosphoserine and the
  like with the heterogens before it looked for them. Each was rebuilt from the
  sequence without its deposited coordinates, left out at a chain's end, or
  gone where the file has no sequence. A system prepared by an earlier version
  from such a structure is worth preparing again. One that is bonded to no
  neighbour is still a heterogen where the whole structure is stripped, and a
  selenomethionine removed as one is now said; beside a kept ion it is kept, as
  before, and replaced.
- Replacing a modified residue is said as a warning, with what each loses (the
  phosphate of a phosphoserine, the pyridoxal of an LLP lysine), in the log and
  in the Methods. It was a note that named the replacement alone. Where a
  chain's declared sequence does not match the residues modelled in it, so that
  nothing unresolved can be built there, the Methods says so.
- The analyses read the chemistry of a ligand given as a MOL2. They read SDF
  alone, so its charge was guessed from the coordinates. Setup now saves the
  molecule it simulates as an SDF beside the MOL2. In a study set up before,
  the MOL2 is read, and used only where the charges worked out from its atom
  types sum to the net charge that setup recorded.
- A file given as `ligand_chemistry` that is not the ligand simulated (without
  its hydrogens, say) was passed over with nothing said. The report says why.
  It also gives the net charge of the chemistry that was read.
- A figure gives no error where the report gives none. A mean withheld for too
  few independent samples kept its computed error in its record, and the figure
  drew the band and "93.13 ± 0.14" beside a report that said no error is given.
  A mean still drifting is said so, not said to have too few samples.
- The report says a ligand's net charge, how its partial charges were made and
  where it started, from what setup now records (`net_charge` and
  `partial_charges` in `ligand_poses`). Only the log said them.
- The report says that a metal in a protein site is held by charge and
  Lennard-Jones terms alone, gives the log's advice to check it, and counts the
  crystal waters at the metal that were not kept (two at trypsin's calcium in
  3PTB). What setup keeps and removes has not changed.
- "Missing heavy atoms were built" was said of every structure. The report says
  what was built, what was left unbuilt at chain ends and which residues were
  replaced; of an older study, that any missing atoms were built.
- One saved temperature is not judged as a mean. The list of every setting used
  gives what setup worked out in place of `None`, and says where a precision
  was asked for on a platform that has none. The report names the inputs the
  study keeps, and what the structure's header says it is.
- The analyses read a ligand's chemistry from the file setup recorded for
  it, whatever the file is called. `--ligand hit1.sdf --ligand-name BEN` was
  set up rightly, and `pl_interactions` then looked for `BEN*.sdf`, guessed a
  charge of -1 for +1 and left the salt bridges out. Several ligands, and
  several copies of one, are each read from their own file. A recorded file that has
  changed since is not used, and the report says so. A guess saved by an
  earlier analysis is no longer read back as setup's own answer. Analyse such
  a study again (`fastmdx analyze --rerun --output STUDY`) to have its salt
  bridges.
- The report says "resolved during setup, protonated for pH ..." only of a
  ligand setup fetched and protonated. It said it of any file found there,
  one you gave included, which is used with the protonation it has.
- The report says when the ligand touched no protein atom in the reference
  frame, and frames with none of the interactions are no longer counted as a
  binding mode ("1 binding mode(s) seen; the most common held 100%" was said
  of a ligand in the solvent).
- **An umbrella's windows are not started from a pull that was cut short.**
  Killed part way, the pull that seeds the windows was taken as finished when
  the study was run again, and the windows past where it got started from its
  last frames. It is moved to `superseded/` and run again; one named by
  `umbrella.seed_from` is refused. A study whose pull is still running is
  refused before anything of it moves.
- "Scattering 73.3 times what their own errors predict" gave a ratio of
  variances as a scatter; replicas and segments are now said to scatter 8.6
  times as far. The verdicts are the same.
- Two segments, or five and more, whose means differ no more than chance
  allows are said so, not told that they disagree beyond their errors. Five
  and more that do differ are no longer told that their errors are too small:
  they may sit at different values.
- A quantity with the same value in every frame is withheld for that
  (`analysis.sampling.no_variance`), in the record, the report's checks, a
  joined run and a reweighted mean; it was told to run longer.
- A reweighted mean refused for its correlation gives the inefficiency it was
  judged on, in its text and its record; it could say more than the 25
  samples it was refused for not holding.
- `python -m fastmdxplora.validation.cross_tool observables` places the
  molecules as the analyses image them before it measures. Its reference
  RMSD selected `name CA`, which also takes a calcium ion (resname CA)
  wrapped on its own across the box, and its reference Rg read raw
  coordinates, where a ligand in the Rg selection can sit in another
  periodic copy; on trypsin the 2.6.1 command missed its 1e-3 nm threshold
  for these two reasons (0.698 nm on RMSD in 9,972 of 10,000 frames; 0.145
  nm on Rg in the 2,059 frames the bound benzamidine sat in another copy).
  It now selects `protein and name CA`, places a protein's chains together
  by their closest contact, and moves each other molecule of the Rg
  selection whole to its copy nearest the protein, searched exactly so a
  dodecahedron or octahedron is placed right too, saying in how many frames
  it moved one. Against the run's own `rmsd` and `rg` it agrees to under
  1e-5 nm on an ion and a wrapped ligand, a ligand far out in a
  dodecahedron, a ligand of two residues, a water across the box face and
  a protein of two chains, for a trajectory written with each molecule
  whole, as OpenMM writes it (on the reference frame itself MDTraj's
  float32 superposition reads up to about 2e-4 nm where the reference
  reads 0). The RMSD uses the run's recorded reference frame. Where the
  run's rmsd selection or superposition differs from the reference's, the
  Rg selection includes water (which the run wraps into the box rather
  than placing beside the protein), or a selection takes different atoms
  in MDTraj and MDAnalysis (whose `protein` leaves out SEP, TPO, PTR and
  the NH2 and NHE caps), that observable is printed NOT COMPARED rather
  than judged. A frame identical to the reference reads an RMSD of
  0 where MDAnalysis can give NaN. `observables` no longer needs ProLIF.
  No result of a 2.6.1 run changes.
- `friction_per_ps: 0` is refused where a study is checked and where it
  runs: Langevin dynamics at a friction of 0 has no thermostat, as `verlet`
  has none, and a "300 K" water box sat at 197 to 201 K. An older study
  run that way, or with `verlet`, is not extended or carried on, and
  is told what to do instead; its analyses and report still run, and the
  report's Summary, Methods and slides say it had no thermostat.
- A production checkpoint named by `simulation.resume_from` is no longer
  carried on at constant volume unsaid. A continuation has no NPT stage, and
  with no `ensemble` stated that read as NVT, so an NPT run continued as the
  refusal of a second equilibration advised became an NVT one. It is refused
  (`simulation.resume.ensemble_differs`) until `ensemble` is stated, the
  advice names it, and a continuation is no longer warned that its density
  was never equilibrated. Extending a study by its folder was right.
- The report's Methods state hydrogen mass repartitioning
  (`setup.hydrogen_mass_amu`), without which a 4 fs protocol could not be
  repeated, and `setup.neutralize: false`.
- `cross_tool observables` tells the protein's molecules apart by the
  topology's bonds (MDTraj's, as the run finds them), not by chain
  identifier, and anchors on the molecules the run anchors on: two chains
  written under one identifier were placed as one, 1.98 nm off the run's
  RMSD and 1.80 nm off its Rg on a dimer wrapped chain by chain, and a free
  residue MDTraj calls protein and MDAnalysis does not (SAH, UNK) was
  placed by its centroid where the run places it by its contact. Where
  MDTraj and MDAnalysis read a different number of atoms it says so and
  falls back to chain identifiers. Molecules are placed, not made whole,
  so a trajectory must be written with each molecule whole, as OpenMM
  writes it. Its NOT COMPARED cases print no count of molecules moved, and
  its water check reads the water names setup knows.
- The report's Methods name which of the structure's non-polymer
  components were kept and which removed, grouped by why, from what setup
  decided of each: water and ions in words and counted ("a calcium ion
  (CA) coordinated by the protein", "143 crystallographic water
  molecules"), a removed glycan with where it was attached, others by
  their PDB component codes; beside a supplied ligand, the ions kept and
  every other non-standard residue removed; a structure with none said so.
  A fixed text for the `auto` policy said crystallographic water was
  removed where it was kept on request, never named a kept ion, said every
  ligand that could be parameterised was kept beside a supplied one, and
  described the input's components for a prepared structure (`fixed_pdb`)
  used as given. `keep_heterogens: true` is said as the `keep` policy (it
  was given `auto`'s removals), and `drop` with `keep_water` says the
  water was retained.
- The report's Methods say how protonation was chosen: protein residues from
  OpenMM's fixed per-residue thresholds (Asp and Glu deprotonated above pH
  4.4, Lys protonated at or below 10.0, Cys at or below 8.5 unless
  disulfide-bonded, histidine doubly protonated at or below 6.5 and above it
  HIE or HID by its hydrogen bonds, uncapped termini charged), not computed
  pKa values; hydrogens already in the input retained outside residues
  mutated, replaced or set by hand; states set by hand named; a prepared
  structure (`fixed_pdb`) used as given; a ligand found in the structure
  from the pKa PROPKA computed for it in the complex, one with no ionizable
  group said so, and a supplied ligand file as it is. They said PDBFixer's
  pH "sets the protonation of ionizable side chains", which read as a
  calculation, and gave PROPKA's for every ligand. Production at constant
  volume after an NPT stage is said to keep the box that stage ended with.
  Several ligands are named once each, not as a Python list, and a net
  charge of 0 is not written +0.
- `setup.protonation_margin: 0` is run as 0; it ran as 1.0.
- A reason that `rdf` or `coordination_number` finds no hill near a shell
  gives the curve's highest bin as its highest point, and says it is one
  bin: on sparse counts it gave the bin at the smoothed curve's tallest
  hill, which could hold no pair (0.000 at 0.243 nm, beside where the
  curve first leaves 0 at 0.260 nm, five atoms over ten frames).
- `coordination_number`'s `cutoff: rdf` reads each half of a run in that
  half's own cell: the level its pairs predict far out took the whole
  run's volume, though each half's g(r) is normalised by its own frames'
  (a run whose box changes, as under constant pressure).
- Where `rdf` or `coordination_number` reads no first shell and the curve
  has no shell to describe (still climbing, no hill near one, or a hill
  short of one), the reason gives what the curve measures: where it first
  leaves 0 and, where they can be read, what it averages over its last
  three smoothing widths, with its standard error (where the curve past
  0.8 nm fills them and a line fitted to it there is level within noise),
  and from where, smoothed, it stays above 90% of that (where 10% of it is
  clear of noise), so a `cutoff` can be chosen from its own numbers. A
  curve still climbing is given only where it leaves 0. The smoothing
  width said is the one used (0.050 nm at bins of 0.01 nm; it was always
  said to be 0.035 nm).
- The plan says "temperature swept" or "pressure swept" where a sweep varies
  them, not "300 K, 1 bar (default)", and no "(default)" beside production
  where its timestep was chosen; the run's banner names the force field
  files a study gives, not "amber-openff (auto)"; a selection that does not
  parse is told to change that setting, not to "use one of the values the
  refusal lists", which listed none; a Config with no system shows its
  example on one line as it is written, `systems: [{system: 1L2Y}]`.
- The Config Builder refuses before it starts a run what the command line
  would refuse: a structure file not there, or an id no source could have,
  is said under the form and Run starts nothing; it said "Checks pass" and
  launched a study that exited at once, leaving its folder. "Run as it
  stands" refuses a file whose chemistry stack is not installed, as the
  form's Run does.
- An OpenAI or Anthropic key could be sent to another server: with an
  OpenAI-compatible server saved on the Agent's settings, choosing OpenAI or
  Anthropic there left that server's address saved with the choice, and
  every request then went to it with the key. A provider with an address of
  its own is now asked only there: the page sends no address for it, none
  is saved with it, and a choice saved before with one is read without it.
- OpenAI has no AI model written in any more. `gpt-5`, offered where
  OpenAI's list could not be read, was shut down on 11 Dec 2026, so a person
  given it had an AI model that refused its first request (#105).
  `fastmdx agent model` now asks for the key first and offers the newest
  `gpt-N`, `gpt-N.M` or `gpt-N.M-sol` OpenAI lists for it; where none can be
  read it says why, and the name is typed. On the Agent page, saving with
  the name left empty takes the newest the provider lists for the key given
  (for Anthropic too, the newest `claude-sonnet` rather than the written
  one). A key saved before stays saved when the choice is made again with the
  key left empty; it was dropped. A choice already saved as `gpt-5` still fails
  on its first request until another is chosen.
- A reason `rdf` or `coordination_number` gives for naming no first peak
  calls a hill a shell only where the curve's fall from it is more than
  noise makes over the stretch the fall covers, not more than two values
  differ by. A fall is the widest gap among every value over that stretch,
  and on a level stretch of noise under bulk, with no shell in it, up to
  half of such curves were told they had a shell under bulk that a longer
  run would not change, and given a `cutoff` at a dip of their noise; now 1
  to 5 in 100, fewer the longer the range. Such a hill is said to fall less
  than noise makes over its stretch. A shell under bulk whose trough is
  about as deep as that noise is now told more data would tell. The peak
  named, the cutoff taken and the refusals made are as before: a stricter
  bar for naming passed over the first shell of one frame of a simple cubic
  lattice and named its second, with 25 neighbours.
- A first peak of g(r) stands above the level the curve holds far out where
  there is one: the level its pairs' count makes it hold past its range in
  the cell (g - 1 integrates to 0 over the cell, so a deficit inside the
  range is made up beyond it), where that stands over 1 by more than noise
  and the curve's last stretch past 0.8 nm agrees; elsewhere above 1, as
  before. Anything taking up room in a finite box (a solute, a gap) leaves
  the far curve above 1, and a wiggle on that level was named a first peak
  (eight solutes depleting their water to 0.8 nm in a 3 nm box over 3,000
  frames: a first peak of 1.033 at 0.93 nm on a level of 1.026; a seeded
  sweep of 90 such builds named 3, now none). A level read from the curve
  alone took a crest of a bead liquid's second shell for one (beads of 0.5
  nm: 11 of 1,080 noisy curves lost their first peak) and moved with `r_max`
  (an LJ solute's shell of water hydrogens at 0.59 nm read at some ranges
  and not others); both read again, at every range. A weak shell beside a
  real level is measured from it too, so one that cleared the bar only by
  the level's excess no longer reads (in `rdf`, and in
  `coordination_number`'s `cutoff: rdf`, which then refuses). Water and ion
  pairs, crystals, gases and solutes in gaps read as before, at the default
  range and short ones.
- `rdf`'s first peak and `coordination_number`'s `cutoff: rdf` take the
  first shell g(r) resolves, not its tallest point: water O-H's
  hydrogen-bond peak (0.183 nm) was passed over for the 0.32 nm one, so its
  coordination number was refused or read as about 30 (the next shell's; now
  3.8 at 0.243 nm, two of them its own hydrogens), and a simple cubic
  lattice, whose first two shells stand equally tall, read 18 to 81
  neighbours, or was refused, where it has 6. A shell is a hill the curve
  then falls well away from; its peak is resolved where it clears its bar
  and, with bins narrower than 0.0175 nm, a bin beside it stands three
  scatters clear of bulk or it clears twice the bar alone. An unresolved
  first shell (a hill the curve falls away from) is refused, never passed
  over for a later one, and the refusal says why and what would tell: a
  curve still climbing at the end of the range (a protein against its water,
  whose g(r) climbs to just over bulk at half the box), a shell under bulk
  (around a protein's polar N and O, whose volume holds g(r) under 1; where
  the curve falls from it is said, for a `cutoff` to be given), frames of
  one configuration, or a hill too low, too narrow or falling too little for
  its noise (the first hill that came near a shell, its fall and the fall
  needed are said, from the search's own numbers). A trough that does not
  fall clear below bulk ends the first shell where the curve climbs from it
  into the next (simple cubic at 0.03 nm was read past it, at 25 to 81
  neighbours, and now reads 6 from about 3 frames; from one frame it can
  still be read past; BCC of lattice constant 0.33 nm with atoms displaced
  0.007 nm now reads its 8 first neighbours from about 3 frames, where it
  read 14). A short run draws more pairs (about 1e8 pair distances over the
  run, up to 2,000,000 pairs, never fewer than before; the default protein
  against water O over 45 frames takes about 2 times as long in `rdf` and 3
  to 5 times in `coordination_number`), for less counting noise in the first
  shell's bins (200,000 pairs among 36,000 water oxygens are about one pair
  a frame in each bin of the first shell at bulk density), so fewer frames
  can resolve a minimum. The counts are held in at most 2,000 blocks of
  consecutive frames: the scatter is as before up to 2,000 frames, and past
  them the same per bin to a median within 1% (a frozen run read as one
  frame); 20,000 frames of 1,000 bins took 1.1 GB at its peak, now 0.5 GB.
- `coordination_number`'s `cutoff: rdf` reads a trough where g(r) is exactly
  0 between two shells: a bin empty in every frame read as one observation,
  so the empty gap's scatter grew with the run (4 times its sides' at 50
  frames, 28 times at 1,000) and the trough was refused at any length (6
  neighbours and nothing else within 0.4 nm, refused from 50 to 1,000
  frames, now 6.0). Such a bin takes the correlation of the nearest bin
  whose 7-bin window held a count (inside the excluded core too); a count
  that never changes without being 0, and frames of one configuration, are
  read as before. Where no first shell is resolved, a frozen run is never
  told a longer run would help; a shell under bulk names a molecule's own
  volume as the likeliest cause, not the only one; a hill clear in one bin
  alone is said to be not resolved as a shell, not noise; a cutoff where the
  curve is back at bulk is said to count bulk atoms too; a level trough's
  count is said to change by 1% or less, not to be the same; and two halves
  of one configuration are not shown agreeing.
- A frozen run (one configuration repeated) is asked for frames that move
  only where they would help: `coordination_number`'s trough refusals no
  longer tell it to run for longer, and a frozen curve still climbing at the
  end is offered a range reaching further, not frames that move alone. A
  range with no pair in it past 0.15 nm says so and asks for a range
  reaching further, frozen or not (it was told its frames were all alike, or
  to run longer). A shell under bulk's suggested cutoff is the lowest point
  before the curve climbs back out (to bulk, above the shell by more than
  noise, or well out of the trough), not a wobble on a level shell (0.357 nm
  where the trough was at 0.45 nm). An `r_max` with no bin past 0.15 nm says
  no first peak is looked for. The trough refusal no longer says the curve
  goes lower where it cannot, and gives its smoothing width as it is.
- The Container workflow runs on Ubuntu 24.04, not `ubuntu-latest`, which is
  now 26.04, where the pinned Apptainer package cannot be installed (it
  needs `libfuse3-3`, which 26.04 replaces with `libfuse3-4`), so 2.6.1's
  image was not built.
- A test of the refusal to share a copied study no longer fails where a
  temporary folder's name holds the record's concept ("c7"), as macOS's
  `/var/folders/<two characters>/` can.
- With the folder's defaults file refused, New study no longer says "Checks
  pass" beside an enabled Run: a start there is refused, so Run is not offered
  and the status says why until the file is put right.
- In Settings, This folder: a scroll wheel over a number box no longer
  changes a lab default; Enter then Tab sends a value once, and one typed
  while the last is being saved is saved after it; a read of the file that
  changes nothing keeps a change's Undo and the focus.
- A one-study setting given as `null` in the defaults file is told one
  remedy, to take it out of the file.
- The study pages say what the records say: a trajectory under 1 ns is said
  in ps on Files ("100 frames over 10 ps"), and Files' times follow the 24 or
  12 hours Settings says; end-to-end distance is named so over time; a stopped
  run is said at its stage's own step; "Coloured by RMSF" names the frames
  RMSF used; the Viewer's States show the medoid the cluster analysis
  recorded; the Viewer's XTC frames carry their times and a stopped run's
  frames the interval it ran with; Information names the force field's files
  beside the preset; a failed analysis's row keeps its reason; Analyze again
  on a study never analysed leaves unticked, with why, the analyses its
  Config leaves nothing for; at a phone's width a page opens at its top.
- The Viewer's States sentence names only the way its medoids were found;
  Files' 12-hour times say "3:47 PM", as the status bar does; a failed
  analysis's row is not cut after "e.g."; the status bar's hover for the
  Agent's mode and Unvalidated's description no longer repeat themselves.
- The States sentence gives only the reason a recorded medoid was not used,
  and a clustering that found no state says so; the Overview's last update
  and the Timeline say 12-hour times as the status bar does ("7:05 AM").
- Eight tests no longer fail on a slow runner: the `ulimit -v` 600000
  clustering test holds what glibc's malloc has in use to its bound, not
  the size of its heap, whose free part is the allocator's own; four tests
  of words typed as a run starts read the run's thread once its save has
  landed; the overlay's zoom is pressed again on a plot drawn anew; and two
  tests of a parallel study stopped now send the second SIGTERM once the
  study has said it heard the first.
- Tests: the 12-hour time tests read the pages in an en-US browser, so they
  pass where the machine's locale says "am" (en-GB), and across midnight.
- Opening a shared study into a folder that cannot be written (no
  permission, or a disk mounted read-only), packing one into such a folder
  with `--share`, or saving its `shared_to.json` in a study folder that
  cannot be written ended in a traceback. Each is refused
  (`environment.share.unwritable`), naming the folder; nothing is written or
  opened there.
- Opening a shared study's archive saved in a folder that may not be entered
  ended in a traceback; it is said to be an archive that could not be read,
  as one whose own permissions refuse it is.
- Compare's empty state names the palette's shortcut as this computer
  types it (Ctrl K off a Mac), not always ⌘K. Compare's charts zoom and
  export on their own, apart from the Analysis page's time range; an
  exported chart keeps its analysis's name, and its CSV names each study as
  the legend does. The Overview's Report link shows only where there is
  a report to open: a run's written report, or a study of runs with a run
  finished or carried so far. Loading another folder puts the menu item
  back as it was, opened or refused. The machine item in the status bar
  opens Remote jobs, and says so, only when jobs are recorded; otherwise it
  is marked as doing nothing (`aria-disabled`). The Analysis
  page's empty quick-actions area and the payload that filled it are gone.
  (Prince Otegbulu, #70, #76 to #80)
- The Overview's stopping card shows a change to the study's rule record
  within seconds when the change is asked for while the card is reading:
  the ask was dropped, and the card stayed on the old record until the
  next half-minute poll.
- A remote job's "sent" time and the Agent's "Running version, started"
  line follow Settings' 12 or 24 hours, as the other pages do; the
  Viewer's timeline marks no medoid numbered past the frames analysed; the
  States sentence says one state and one frame in the singular, and a
  clustering with no state does not say its frames twice.
- The side panel's close button stays on the panel at its least width
  (280px), where it was pushed off the edge; tabs that do not fit beside
  it are in a More menu, the open tab always in the row.
- The status bar's "updated" clock says 12 hours when Settings asks for
  them in any browser: an en-GB browser said "15:53:16".
- The last times said in the browser's own hours follow Settings' 12 or 24
  hours: the side panel's log, the notices, Files' times in full, the
  Overview's last update in full, a study's last active time in All
  studies and a remote job's "Asked at"; the status bar's clock says 24
  hours with two figures ("09:05:07") in any browser.
- The side panel's Files reader: the file list is no longer fetched on
  every poll while its tab is not shown; a file asked for that the study
  no longer holds is said so, where nothing was said; a table too long to
  send whole shows its first and last rows whole, with one row between
  saying how many bytes of its middle are not shown, where that line was a
  row of its own and the rows either side were cut mid-row; a table of
  words (.dat) whose lines start with spaces keeps its columns.
- The side panel's reader shows a table of words as MD programs write them
  with its notes ("#", "@" and "&" lines) out of its rows, and its columns
  named as the program names them (PLUMED's FIELDS, GROMACS's axis labels
  and legends, a "#" line just before the numbers, or a first line of
  words, or FastMDXplora's own line of names), else numbered; the first
  note was the header and the others rows. A .dat written as CSV
  (`cluster_<method>.dat`) is read as CSV, where it was one column, its
  notes out of its rows too.
- The side panel closed with the focus in it gives the focus to the
  button that opens it, and opened from that button gives it to the open
  tab, where it fell to the page.
- A table in the side panel's reader is sorted from the keyboard: each
  heading is a button, and says how its column is sorted.
- A study switched while the page was reading the server is shown within
  seconds: the page took a poll asked before its change stream opened as
  having seen the switch, and the server looked at the study for the
  stream after sending the headers the page counts it open on; the switch
  waited for the 30 s poll.
- The side panel's reader says a .dat's notes in words above its table
  (a surface's "provisional", a banner folded), where View showed them
  nowhere.
- The side panel's buttons name the panel and say whether it is shown (a
  peek counts as shown); a table's sorted column alone says how it is
  sorted, with an arrow shown (not read out); More's tabs are one
  stop for Tab, and Shift+Tab from them goes back to More, the menu closed.
- All studies' table says only its sorted column's sort, and its arrow is
  shown, not read out as part of the heading's name.
- The Overview's last update, the line under the study's name that repeats
  it, and the status bar's clock follow a change of Settings' hours at
  once, where they waited for the next status answer and could keep the
  old hours when the change was made while one was being read.
- A setting named as another MD program or habit names it is refused with
  the setting it means here and what to know of it, in the message and in
  its fix: `dt`, `deltaT` or `stepSize` was offered nothing and is now
  `simulation.timestep_fs`, in fs (0.002 ps is 2 fs); `frictionCoeff`,
  `gamma` or `gamma_ln` is `friction_per_ps` (`collision_frequency` was
  offered `barostat_frequency`); `T`, `temp`, `temp0` or `ref_t` is the
  thermostat's `simulation.temperature_K`, also where it was given under
  `setup`, whose `temperature_K` gives only the starting velocities
  (`gen_temp`, `tempi`; `gen_temp` was offered `agent`); under `setup`
  a temperature such as `target_temperature` is the thermostat's (it was
  offered setup's own), and an initial one is the starting velocities';
  `nsteps`, `nstlim`, `numsteps`, `timesteps` or another plain count of a
  run's steps is the production run's `production_steps` (`nsteps`,
  `numsteps`, `total_steps` and `steps` were offered `nvt_steps`, the first
  equilibration's); a stage's length given as a time (`production_ns`,
  `nvt_time`, `npt_ps`, `production_length`) is its `*_duration_ns`, where
  it was offered the stage's steps; output intervals (`nstxout`,
  `nstenergy`, `ntwx`, `dcdfreq`, `restartfreq`) are the trajectory, log
  or checkpoint interval; `ref_p` or `pres0` is `pressure_bar`; a cutoff is
  `setup.nonbonded_cutoff_nm`, in nm (AMBER's `cut` and NAMD's `cutoff`
  are in angstroms); `timestep_ps`, `switchdist`, `emtol`, `maxcyc`,
  `langevinTemp`, `langevinDamping` and `salt` are offered theirs with the
  unit; a setting of `setup` given under `simulation`, or the other way, is
  offered where it is set (`constraints` was offered `restrain`); and so on
  a sweep's axis. Each was accepted with no word once renamed as offered.
  For a setup or simulation setting, a misspelt name is offered its
  nearest setting only where that measures the same thing, in the same
  unit, and is about the same thing, and nothing otherwise (`restartfreq`
  was offered `barostat_frequency`, `timestep_ps` `timestep_fs`,
  `solvent_padding_A` `solvent_padding_nm`, `seed` `steered`,
  `output_interval` the dashboard's `telemetry_interval`); one spelled
  without a unit is told the setting's (`solvent_padding` is in nm), a
  temperature in Celsius is told it is in kelvin, and NTP is read as NPT
  (`ntp_steps` was offered `nvt_steps`). A lower-case `t` is not taken for
  a temperature.
- A value a setting does not accept is offered the accepted one it misspells
  or is another name of (`ntp` is `npt`, `SPME` is `PME`, `cubic` is
  `cube`), and none where it is another thing a letter or two away, which
  was accepted with no word once put in: `nve` was offered `nvt`,
  `nonbonded_method: cutoff` `NoCutoff`, `LJPME` `PME`, `platform: gpu`
  `CPU`, `membrane: POPG` `POPE`, which has no net charge, `DSPC` `DPPC`,
  `forcefield: charmm36m` `charmm36`, a release without those parameters,
  and `agent: validated` `unvalidated`. A lipid, a force field or an ensemble is
  never matched by spelling, and the refusal of `charmm36m`, of `nve` and of
  a lipid says what to know.
- The fix for a misspelt setting says its unit where the message does
  (`solvent_padding` is `solvent_padding_nm`: it is in nm).
- An AI provider's key or a Zenodo token is never shown in an error. One with
  its line's end (pasted so, or read from a file ending in one) raised
  Python's own error, which quotes the whole key; it is now sent without it.
  If such an error is in a log you have shared, make a new key. A token
  Zenodo's answer quotes back is taken out of it, as an AI provider's was,
  and a key is no longer sent on to another address its server redirects to:
  that address is said, to be given in its place.
- What is given as a key or an address is checked before it is saved, in the
  terminal and on the page. More than a key (a line break, a space or a curly
  quote inside, quotes around it, `Bearer` or a variable's name before it) is
  refused unshown (`environment.credentials.malformed`), as is a key pasted
  on several lines in a terminal, whose first line was saved over a good key
  and whose second was taken for the AI model's name. An address with no
  `http://`, or with a password in it, could never be asked, took the last
  address's key with it, and was said with its password; it is refused
  (`environment.model.address`). A variable holding only a line's end is no
  key, and a key refused from the environment is said to be from there.
- The Agent says what a refusal from its AI model's provider means and what
  to do, with the provider's own words after, where it said "refused the
  request (N)" and the raw answer: a key refused
  (`environment.credentials.refused`), an AI model the provider has not got
  for the key, as one retired (`environment.model.unknown`; a choice saved
  as `gpt-5` is told to choose another, #105; on a server of one's own, a
  name not there or not loaded), an address with no AI model's endpoint, a
  rate limit, and the provider's own failure. An account with no credit left
  or at its spending limit is said so and asked once
  (`environment.credentials.no_credit`), where a 429 for it was asked four
  times over some seconds and said to be a rate limit; a country the
  provider does not answer from, and a text its moderation refused, are no
  longer said to be a refused key; a wrong name answered with a 400, as
  some OpenAI-compatible servers do, is said to be one; a request too large
  for the account's rate limit is asked once. The provider's sentence is
  shown rather than its whole answer. An error part way through a reply is
  raised in every shape a provider sends it, where one beside a choice left
  the reply cut off and taken as finished, and never says the key. A server
  of one's own is named by its address. The Agent's evaluation stops on a key
  refused, an account with no credit or an AI model not there, as it did on
  one not chosen.
- The Overview's last update has no hover text when its record gives no
  time, where it said a dash; a study switched to with no live record yet
  keeps none of the study left's checkpoint or time in its hidden cells.
- The GUI stopped by SIGTERM (a job's end) or SIGHUP (a closed terminal)
  says "GUI stopped (SIGTERM)." or "(SIGHUP)." as it says "GUI stopped."
  after a Ctrl-C, where it said nothing; with its terminal gone, a study
  still running is no longer said in a traceback that ended it with exit 1.
- A Ctrl-C to a GUI whose output's reader is gone (`fastmdx gui | tee log`,
  tee ended first) stops it quietly with exit 0, where it ended in a
  BrokenPipeError (exit 1, or 120 with "Exception ignored" as Python
  exited).
- The Files page, drawn again as a run writes, keeps the focus on the
  same file's same button, or on its section's where the file is gone; it
  fell to the top of the page at every change. Find's caret stays where it
  was, and a row's menu open meanwhile gives the focus back to its button.
- A report's links work in the GUI's side panel: its files open in a tab
  or are saved, and "Open full size" opens the figure, by the GUI's own
  hand, where the report's sandbox let none of it happen. In a tab of its
  own, "Open full size" opens there, and Download says to use the Files
  page. A report written before this keeps its old links until its report
  phase is run again.
- A report kept open in a tab of its own while the GUI opened another study
  opens none of that study's figures or data files: such a link says to open the
  report again from the GUI, where the other study's file of the same name
  opened.
- The GUI's address, where its key is saved, and "Press Ctrl+C to stop."
  are written out as they are said: to a file (a batch job's output) they
  waited in Python's buffer until the GUI ended. A stop that comes while
  `fastmdx gui` says them, or as the GUI kept after a `--dashboard` study
  says where it runs, stops it as one that comes later does.
- A browser tab left open as the GUI is started again says so, and what
  address to open, where it said "The server did not answer" and asked
  some 160 times a minute without end; once the new address is open in the
  same browser the tab goes on by itself, its live updates too, New study is
  checked again, and machines that could not be read are.
- `explore --dashboard` in a batch job ends with its study: a SIGTERM (a
  job's end) while the study ran stopped it, and the GUI then waited for a
  Ctrl-C until the scheduler killed the job. A Ctrl-C at a terminal and the
  GUI's Stop still leave the GUI up to look at the study. A closed terminal
  (SIGHUP) while the study ran no longer leaves the GUI's key file.
- The command shown for a study (the Config Builder, and the line in its file)
  says a value that is FastMDXplora's own where your `fastmdx-defaults.yml`
  says another: 300 K given beside a default of 310 K was left out, and the
  command ran 310 K in that folder.
- The Config Builder's plan says there is none while the form is refused,
  where it said "Being worked out", and a refusal goes from under Run once it
  no longer holds. A results folder that holds something is said before Run is
  pressed, for as long as it does, as is one that cannot be made or whose own
  `fastmdx-defaults.yml` is wrong; Download and Copy command stay offered. A
  config file checked is not given the form's advice.
- "Apply range" on the plots of a report written from now on works where the
  GUI shows the report.
- 1 bar chosen in the Config Builder beside a `pressure_atm` in your
  `fastmdx-defaults.yml` is written in the file, as any usual value chosen
  over another spelling of yours; it was left out, and yours was run.
- A config file whose report title has several lines is read again: its
  command, given in a comment at the file's head, ran past the comment.
- The side panel shows the figures of a Markdown file (every one of
  `report.md` was missing in View), and its links open the study's files in a
  tab. Above a study's own HTML page it says what the page names beside itself
  and is not loaded there (scripts, style sheets, videos). Below 800 px, a
  file's eye on the Files page opens the study panel, where it showed nothing.
- A study's file whose folder or name holds a `%`, `#` or `?` opens and is
  downloaded from the Files page, the side panel and the standalone
  dashboard, where it was not found.
- In a study of runs with no analysis figure of its own, the Files page no longer
  offers "Every figure as SVG", which answered 404: each run's figures are in
  its analyses' zips.
- A setting given nearer a run replaces the study's under every name it has.
  A system's `pressure_atm: 2` under the study's `pressure_bar: 1.5` ran at
  1.5 bar, and `--simulate-pressure-atm` over a file's `pressure_bar` was
  ignored; `--simulate-production-steps` over a file's `duration_ns` was
  refused as two lengths. The same holds of the equilibration lengths, a
  force field by name or by files, `heterogens` and `keep_heterogens`,
  `selection` and `select_atoms`, a ligand's two names and `setup_from` and
  `prepared_from`, for a system's block, umbrella windows among them, a flag
  and `explore(options=...)`. In a file `forcefield: auto` and
  `keep_heterogens: false`, which every record writes, replace nothing.
- A flag replaces a system's own value too, as the docs said, and says so:
  its analysis options one at a time, and its `plumed` block under
  `--simulate-plumed-script`.
- `pressure_bar` beside a `pressure_atm` that is another pressure, in one
  place, is refused; bar was run and the other was not read. A study whose
  record states two is read by the one it ran at, which is said, and one of
  several runs is finished, analysed again and reported with the settings its
  first runs had.
- A study that names an analysis (`analysis.include`) and runs no production
  is refused by `fastmdx explore`, its dry run, the GUI and `check_study`
  before anything is built. It ran its equilibration, did none of them and
  exited 0. One that names none still equilibrates only.
- `water_sites` named where the frames are saved without water, the default,
  is refused there too; it failed once the whole simulation had run.
- The warning that a box is too small for the cutoff reads the bounding
  sphere of what setup keeps of the structure, as OpenMM sizes the box from
  it, not the file's longest side, its crystal water included. It said setup
  would refuse studies that setup prepared, and missed boxes too small. The
  padding it advises is rounded up. The estimate of the box counts crystal
  water kept with `keep_water`. Setup's own line on growing the padding gives
  the width it needs, the barostat's 10% included.
- Segments are not joined, nor a study extended or resumed, after a piece
  whose trajectory file is gone or holds fewer frames than its run recorded
  (a full disk, a power failure, a copy cut short;
  `simulation.resume.frames_missing`). The missing frames left a jump at the
  join and every later frame a time too early, with nothing said. The file
  is named, with what to do, before anything runs or is moved. A last
  segment cut short is joined as it is, with a warning, and the report says
  how many frames are missing. A study of one piece whose production is whole
  is carried on: nothing is joined, its analysis may read another file, and
  frames missing from its own are said, on the console and in the report.
  `resolved_config.yml` says in its header which folder a trajectory named by
  a relative path was named from, so an analysis stopped part-way is finished
  on it, an extended study's too.
- `fastmdx resume` is no longer offered as the fix for a run it
  refuses for missing frames or for a run with no thermostat.
- `Cluster` and `DimRed` make whole a molecule given split across the
  periodic boundary, as every other analysis does. Run from Python on a
  trajectory straight from `md.load`, one state wrapped atom by atom read as
  several clusters. Studies run by `fastmdx` were made whole as they loaded.
- A projection's figure numbers its frames as its data file does where the
  analysis starts after the first frame.
- A projection centres its coordinates, and saves their mean structure, in
  double precision. Over several hundred thousand frames of a nearly rigid
  selection far from the origin a coordinate of the mean was up to 0.03 nm
  off. Principal components of ordinary studies do not change; a t-SNE or
  UMAP map from the same seed can come out arranged differently.
- A config that extends a study (`simulation.resume_from` naming it) and
  states a setting or a system that is not the study's is refused before
  anything runs (`simulation.resume.setting_differs`). The setting was
  dropped without a word: a study at 300 K extended "at 350 K" ran at 300 K.
  The study's own settings said again are taken as they are, its
  `duration_ns` beside `extra_ns` among them; another `duration_ns` beside
  `extra_ns` is refused, where `extra_ns` was dropped. `device_index` is now
  used, and analysis, report and phase settings that are not used are named
  in a warning. `fastmdx explore --dry-run` says how much an extension would
  run, or why it would not, instead of asking for a system.
- A study made with `setup_from`, a replica that shares its water among them,
  can be extended and resumed, from any folder. It was looked for a prepared
  system of its own and refused. Where the system it simulated is gone or is
  another one now, that is said before anything runs or is moved.
- `fastmdx resume` says that the analyses or the report did not finish, and
  exits 1, where they failed; it said they were run. It names each analysis
  that failed, as an extension does.
- A checkpoint records which prepared system its run simulated, and is not
  loaded into another one with as many atoms. A study killed after it was
  simulated again from another system was carried on with its first.
- `join_finished` and `join_segments` read a trajectory saved without its
  water, the default; every such join was refused.
- A study split into segments with no length stated runs the default 2 ns at
  any timestep; it ran 1,000,000 steps, 4 ns at 4 fs. Every segment ends on a
  frame and writes frames at the whole study's spacing, and segments after
  the first start from the first one's prepared system rather than each
  preparing its own.
- The documentation no longer says that protein-ligand counts agree with
  ProLIF once the settings are matched. Hydrogen bonds did on the system
  checked, though some acceptors differ. Hydrophobic contacts do not at any
  distance: ProLIF leaves out methyl carbons and takes a thioether's sulfur,
  where FastMDXplora takes PLIP's atoms (every carbon bonded only to carbon
  or hydrogen). `docs/interactions_design.md` sets out the atoms, and how to
  give ProLIF the same ones. The hydrogen-bond criterion is no longer credited
  to McDonald and Thornton there or in `docs/interactions.md`; their limits
  are wider. No result changes.
- An OpenAI-compatible server is asked without a key where none is given, as
  the page says a local one may be. The Agent refused to ask it, and any word
  had to be typed as a key.
- What an AI provider answers is read whole. A reason beside a bare "Bad
  Request" is said; an account with no credit is known by a code given beside
  the error, by Moonshot's code, and by a 402 in the middle of a reply; and an
  empty error field no longer ends a good reply. Nothing in a provider's words
  moves the terminal they are shown in.
- A provider's list of AI models is read where its server has moved it, with
  the key; it came out empty. A redirect that cannot be read is no longer
  blamed on the key. Zenodo's token is no longer sent on to another server
  Zenodo redirects to.
- The fix offered for `forcefield: charmm36m` says that `charmm36` is a
  release without the CHARMM36m protein parameters. It listed `charmm36` with
  nothing said.
- A study run again (`--force-overwrite`, `--rerun`) and stopped is carried on
  by `fastmdx resume` as it was last asked for. A study of several clears
  every run before the first one starts: stopped in its first run, it left the
  others' earlier results and records in place, and the resume took them as
  done at the settings of before, or ran them at those. A study of one run
  stopped as it was cleared did the same. An umbrella study is cleared once
  the system its windows share is prepared, so one refused before that (a
  `setup_from` with nothing there) keeps its windows. Prepared again with
  another setup, it pulls again too: the pull made in the system before was
  used. Results kept through a symbolic link are cleared by removing the
  link.
- A Config run again in a study's folder takes your defaults
  (`fastmdx-defaults.yml`) as its first run did. They were left out of every
  run of a Config into a folder that held a study, so with a lab's 310 K and
  pH 7.0 a run with `--force-overwrite` or `--rerun` ran at 300 K and pH 7.4,
  as did `fastmdx simulate -c` after `fastmdx setup -c`, and a window run
  again with `--rerun-window` was combined with windows run at 310 K. The
  check an AI app and the Agent make now says the same.
- A phase not run again is recorded as it ran. `fastmdx analyze -c` and
  `report -c` wrote the Config of that run over the study's
  `resolved_config.yml`, each setting it left unset as FastMDXplora's
  default, so the record of a study run at a lab's 310 K said 300 K, or what
  a Config edited since gave; the study extended, resumed or simulated again
  from that record then ran at that temperature. The terminal says where the
  Config or your defaults now give another value than the one it ran with.
- To check a study made before this, compare its `resolved_config.yml` with
  `simulation/simulation_parameters.json` and `setup/setup_parameters.json`
  (under `runs/<id>/` in a study of several, `segment-*/` in one extended,
  and `shared_setup/` where its runs share a setup), which say what each part
  ran with. A record found wrong is now said, and the study carried on, or run
  again without its Config, as it ran; `fastmdx report -c <config> --output
  <study> --force-overwrite` puts the record right. A piece already run at
  another temperature than the one before it is found when the study is next
  extended or joined, which is then refused (above).
- `fastmdx explore --dry-run` refuses a folder that holds results of the
  phases asked for, as the run does without `--rerun` or `--force-overwrite`,
  and the check an AI app and the Agent make says that the folder has run.
  Where no simulation is asked for, it has no notes on one.
- The plan an AI app and the Agent are given for a study carried on
  (`simulation.resume_from`) is of the piece that will run: the study's own
  temperature and pressure, no equilibration, and the length added. It was
  planned as a new study (300 K, NVT and NPT, 2 ns by default). Settings of
  the analysis, the report and the folder that the run does not use are
  named. A setting the study does not have, a study that cannot be carried
  on, and a name that is no study are refused at the check, as the run
  refuses them, not once started; with systems given beside it, such a name
  was planned and started as a new study.
- An AI app's `save_study` saves a study of several systems where your
  defaults fill a setting for only some of them. It failed, saying only
  `'simulation'`.
- `fastmdx explore --dry-run` of a study carried on
  (`simulation.resume_from`) also names the segment it would write and the
  settings given that it would not use, and refuses what the run refuses: a
  study that is running, and a length with less than one frame in it, a total
  or the rest of the plan too, which failed once it had been simulated. A
  word given in another letter case (`constraints: hbonds`) is taken as the
  study's own.
- `fastmdx explore` with a `systems:` list refuses a `simulation.resume_from`
  that names nothing there before anything runs, as it did with none. Each
  system was prepared first, and the simulation then failed. The analyses and
  report of a study whose record names one are run again as before.
- The Config Builder refuses 1 bar typed beside a pressure in atm, with or
  without "Write every setting". The short file left the 1 bar out as the
  default and ran at the other without a word.
- A metadynamics surface over two variables or more that is refused is
  recorded as provisional, as a one-variable one is. It was refused and
  recorded as not provisional, so its figure and data file did not say so,
  and averages reweighted from the run were said to rest on a converged bias.
  An older record that is refused and says it is not provisional is read as
  provisional: run the study's analyses again for them to say so.
- A metadynamics surface is summed with the hills PLUMED laid. PLUMED ends
  each hill where the exponent of its Gaussian reaches 6.25 (3.54 `sigma` in
  one variable) and, from 2.8, stretches it to reach zero there; whole
  Gaussians were summed. On a run of 100,000 hills the surface differed from
  `plumed sum_hills` by 0.117 kJ/mol RMS, and by at most 0.278, within 20
  kJ/mol of the minimum; with PLUMED's kernel it is the same. The kernel is
  read from HILLS (`kerneltype`), and the surface, its drift and convergence,
  and the reweighting (the bias each frame felt, and `c(t)`) all use it. The
  basins that crossings are counted between are found as before, on whole
  Gaussians: the edges of cut hills can pass for minima in a flat well. A
  file that names none, or one not known here, is summed as before. The
  record says which was named and which was summed (`hill_kernel`). The
  checks and their limits are the same. The surface takes a third of the
  time on two variables, and its memory no longer grows with the run's
  length. A surface already recorded is read as it is.
- `fastmdx resume` carries on a stopped umbrella study. It was refused as
  prepared with other settings, since the record of the system its windows
  share names only the settings the Config stated; and a window that had begun
  was refused as a set of windows with no centres.
- No test asks another host through `curl`, `wget` or `ssh`. The remote tests
  laid out a machine from this computer's `/usr/bin`, and the script
  `fastmdx remote` runs there asked conda.anaconda.org with the `curl` it
  found. The suite puts stand-ins for `curl`, `wget`, `ssh`, `scp` and `sftp`
  first on PATH, also on a PATH a test lays out from this computer's
  programs, and a test not marked `network` that asks fails by name.
- `compare_environments` reads a path to one of a run's own files relative to
  the folder that run recorded, so one study run in two folders agrees. The
  analysis records the trajectory and topology it read by their whole paths,
  and `analysis.trajectory` and `analysis.topology` were study differences
  wherever the folders differed. A run copied elsewhere since is read by the
  folder it recorded, a path outside the run is compared whole, and
  `read_within_the_run` names each setting read this way, with the folder and
  the path in each environment.
- A manifest names the version of scikit-learn and of the OpenFF toolkit
  where the module gives none: they were looked up by the name they are
  imported by, not the one they are installed as, and recorded as `loaded`.
  A report on a run that recorded no software names PDBFixer, which has no
  `__version__`, among it. PROPKA is `null` where a run did not use it,
  installed or not, as when the study gave its ligand as a file; a run whose
  setup worked out a ligand's protonation records its version.
- CI: a job GitHub never gave a runner ("not acquired by Runner of type
  hosted") is asked for again by itself, once. A job that ran and failed
  never is, and a run that has one, or whose branch has a later run, is
  left as it is.
- A stopping rule (`simulation.stop_when`) naming an analysis that does not
  exist is refused as that, with the nearest name. `rmsdd` was said to
  record "no single mean to judge". One naming an analysis that the study's
  own `analysis.exclude` leaves out is refused before the first piece runs,
  not after it.
- Named a results folder with a `fastmdx-defaults.yml` of its own, New study's
  fields say that file's values as your defaults, as the plan and the run take
  them; they said the workspace's.
- "Sequential" chosen in New study beside workers, or over your defaults, is
  written; it was left out and the study ran in parallel. So is any other
  scheduling setting put back to FastMDXplora's own over yours.
- 1 bar typed beside a sweep of `pressure_atm` is refused as 2 bar is; it was
  left out unsaid.
- New study's refusal for a run of another window goes when that run ends or
  the study may start.
- A value out of its range taken back by its own button no longer holds Run.
- The side panel's "Not loaded here" names the scripts and styles a page asks
  for before its `<base>`.
- Every Run in "A config I have", the phone's and Ctrl+Enter too, runs the file;
  two sent the empty form behind it. Another path typed is checked first.
- "Atoms analysed" typed in New study is kept where your defaults give
  `selection`; yours was analysed.
- The run's banner says the force field files or name, pH and temperature the
  run takes, whether a system, a flag, `FastMDXplora(options=...)` or your
  defaults gave them.
- A `fastmdx-defaults.yml` whose selection does not parse is refused by name; the
  study was blamed.
- A ligand supplied as a file and named for no residue of the structure is
  refused where the structure holds a ligand none is named for. Setup removed
  that one and started the file's at its own coordinates, with exit 0:
  trypsin given `BEN_ideal.sdf` with no `ligand_name` was prepared with
  benzamidine 2.2 nm from its site. The refusal gives the name to use, and
  how to say that the file's coordinates are meant (`ligand_pose: file`, a
  docked pose or an unbound start). A study that relied on the file's
  coordinates beside another ligand now has to say so. Studies already
  prepared are not touched.
  Fewer files than the structure has copies of the ligand is now said.
- The refusal that asks for a local structure's ligands as files gives the
  whole command, with the residue name, and says to check the
  file's protonation: an ideal file is usually the neutral form. Its code is
  `setup.ligand.chemistry_needed` (was `setup.structure.undetermined`).
- `--ligand-pose` (`--setup-ligand-pose` with `explore`) takes only `auto`,
  `structure` and `file`, and its help lists them.
- A stopping rule (`simulation.stop_when`) is checked against each run the
  study makes, before its first piece. Each run's settings are the study's
  with its system's and its sweep values laid over them. A study whose
  analysis phase is left out (`exclude_phase: [analysis, report]`) is refused;
  the rule was dropped without a word. So is one whose rule is given only by a
  system or a sweep. A system that leaves out what the rule judges is named;
  before, it ran its first piece and recorded no mean to judge. A study whose
  systems all run it is accepted; before, it was refused if its own `include`
  left it out. A system's own length and bias are judged too. A study begun
  before can still be resumed. `fastmdx simulate` of a study with a stopping
  rule is refused too: use `fastmdx explore`. With `budget_hours`, it is
  refused before setup is run. A rule that your defaults give is refused by
  the file's name.
- A system's `analysis.include` replaces the study's `analysis.exclude`, and
  the other way round. Both reached the run, which refused them once it had
  simulated.
- The report of a run no longer lists `stop_when: None`, and a bad
  `analysis.selection` is refused under that name too, not only as
  `analysis.select_atoms`.
- A provisional metadynamics surface says why it is provisional. Its files,
  the reweighted averages and their figure said that the bias had not
  converged, also where the surface was refused for another reason, such as a
  barrier crossed once. The report's section of the surface says it too; only
  the figure's title did.
- The fix offered for a friction of 0 gives the range, and the one for a
  checkpoint of another ensemble or timestep, or carried into equilibration,
  names the settings to change.
- `report/dashboard.html`, and its copy in `project_bundle.zip`, says how the
  run ended. It was written during the report phase and never again, so the
  page of every finished study said "Running" (2.6.1 too). A run stopped when
  asked says "Stopped", not "Failed".
  So does one whose extension was stopped, which said "Completed".
- The bundle holds the study's manifest and live record as the run left them; a
  report written again could carry the ones before.
- OpenMM's CUDA plugins that cannot load where there is no NVIDIA driver are
  one line of information saying so, not four warnings on a healthy run. It is
  a warning where CUDA was asked for, or where the computer has an NVIDIA GPU
  (a container started without `--nv`).
- A platform asked for that OpenMM does not offer (`--platform CUDA` with no
  driver) is refused as that, with the platforms there are. It ended in
  "OpenMM not installed" and "list index out of range".
- `fastmdx simulate`, `analyze`, `report` and `setup` given no study or
  structure say what they read and how to name it, not that "explore requires
  a system". A flag spelled as `explore` spells it (`fastmdx setup
  --setup-forcefield`), or as the phase's own command does, is still refused,
  with its name there. The examples of `fastmdx --help` are one study run a
  phase at a time in one folder, and follow from one another.
- Where RCSB cannot be reached, the fix says to download the file elsewhere
  and give it as the system, not only to wait, for one system or several. So
  does a refusal (403), which a site's proxy gives in RCSB's place; what
  the proxy itself answers (a refusal, a password asked for, a site it could
  not reach) is said as that.
- "What would fix it" under a platform that is not there gives the step ("Ask
  for CPU, or `auto` for the fastest."), not "Take the step the refusal
  names."
- A study saved as `runs/<name>`, as `docs/first_study.md` does, opens as a study
  of its own and is listed on All studies. Its Overview said that a link to a file
  outside the study was not read, of a folder holding no link.
- A run's warnings are listed after its problems and counted apart: with no NVIDIA
  driver a healthy run showed "4 problems", each with "No remedy is recorded.".
  OpenMM's plugins for one platform that did not load are said in one, with why.
- A run that fails while its Overview is open says why and what would fix it
  within seconds; it said "Failed" alone for up to half a minute.
- `docs/first_study.md` names the form's own fields and button, and says that the
  study takes minutes only with a graphics card.
- A results folder given in New study is the one written to: `runs/smoke` was
  written to `runs_smoke` and `my study` to `my_study`, and the form said
  otherwise.
- A study given `prepared_from`, the earlier name of `setup_from`, is given none
  of your setup defaults in New study's file, which named a pH nothing was
  prepared at. The command line was right.
- `save_selection: ALL` and `*`, which save every atom, are no longer refused
  before the run.
- `fastmdx analyze` where there is no trajectory to read (a study only set up,
  one whose simulation was cleared, a mistyped `--trajectory` or
  `--topology`) is refused before anything is cleared. It said "analysis
  complete" and exited 0, its earlier results gone where it was forced. In a
  study of several, a run without one is left as it is and counted as an
  error, and the others are analysed.
- A run of a study stopped as it was being cleared is not extended: the study
  is resumed first.
- The Agent page says that a server answered with a web page, or with
  nothing, and what to check, as the command line does. It asked three times
  and said "The reply was not a YAML mapping." A server that sends its reply
  whole, not as a stream, is read.
- `--rerun-window` checks that the study's shared system is the one asked for
  before it moves a window aside, and that the windows kept ran at the
  temperature the Config now gives.
- An umbrella study's free energy is computed at the temperature its windows
  ran at. One given in the system's own `simulation` block was not read, and
  the windows were recombined at 300 K.
- **A study run again from its record, or copied, is analysed from its own
  frames.** `resolved_config.yml` named the study's own trajectory by its
  absolute path. Fed back as it says to be, it simulated a new study and then
  analysed the first one's trajectory, so the reproduction agreed to every
  digit; a copy whose report was written again was analysed from the
  original's; neither said so. The record no longer names the study's own
  trajectory or topology. In records already written, 2.6.1's included, a
  path that is the production of the folder the study ran in is read as its
  own, wherever the study is now. An analysis made from another study's
  frames is said at the top of its report, once written again; where an older
  record cannot tell (another trajectory is now in a folder of the study's
  name), the report says that, and an analysis reads the study's own.
- A study that simulates and names another trajectory to analyse
  (`analysis.trajectory`) is refused; it analysed the other one with no word.
  To analyse a file, leave the simulation out. A finished study analysed
  again from another trajectory (`fastmdx analyze --rerun --trajectory`) says
  so in its log and its report.
- A stop asked as a finished run writes its page and bundle is acted on once they
  are written. The run was said to have failed, with every phase of it ended well,
  and its bundle's copy of the page could still say "Running". A bundle of up to
  1 GB is refreshed in a copy, so a process killed meanwhile leaves the one before.
- `report/dashboard.html` of a report that failed alone no longer says "Stopped"
  beside "Failed".
- A study run one phase at a time (`fastmdx setup`, `simulate`, `analyze`,
  `report`) is recorded in `resolved_config.yml` with every phase it ran. It was
  recorded as its setup alone, and in its bundle as its report alone.
- The report of a study killed before its first piece ended, then resumed, says
  the temperature it ran at in its Summary, and judges the mean temperature
  against it.
- A refused setting in New study stays marked where the form is drawn again, as
  when its structure has been read. It kept the words and lost the mark.
- A message typed to the Agent while it asks "Run it" or "Not now" (or whether to
  stop a run) is sent. It was taken as no and answered "Not run.", and the Agent
  never had it.
- "What setup will build" reads the ligand files New study is given: their atoms and
  the net charge each file states are counted, with the ions that balance it, and a
  ligand named for no residue of the structure is said so. The Agent's plan names a
  list of ligand files by their names, not as Python writes the list.
- **A GPU-hour budget prices each run by its own settings.** Where a study
  makes one run, a length given in its system's own block, or by a sweep of
  one value, was not seen: a 19-hour run started under `budget_hours: 0.01`.
  So did one whose phases were given wrongly, which is now refused before
  setup. Each run is priced on its own platform and precision, and a study
  that asks for no simulation is not priced. The refusal says the budget as
  given; it said 0.0 for 0.01.
- "What setup will build" and the cost in New study are of the study with your
  defaults, as the plan and the run are; they were of FastMDXplora's own padding,
  length and frames.
- The banner of a study run from Python says the settings given to
  `explore(options=...)`, `setup()` and the other calls. It said pH 7.4 and 300 K
  of a run at others.
- "Write every setting" over your defaults' `pressure_atm` writes that pressure
  alone; it was refused as two pressures.
- Defaults that give only `execution` are written into New study's config, so it
  runs its runs the same way where that file is not.
- New study's check refuses a stopping rule that Run refuses, such as one whose
  ceiling is below the first piece.
- New study's changes list a value of FastMDXplora's own chosen over yours.
- A refused defaults file in the workspace no longer holds Run for a results
  folder that does not take it.
- A results folder `../x` that leads out of the workspace is refused, with why. It
  was written to a folder of another name inside it.
- A study started at the moment a page asks whether one may start is not refused.
- **`fastmdx resume` no longer runs a finished metadynamics or steered
  production again.** Stopped in its analyses or report, such a study was
  read as not begun: its trajectory and hills were replaced, and "Production
  had not begun" said. Its analyses and report are run now, over what is
  there. One cut short, which no resume can carry on, is left as it is and
  refused with the command that runs it again and saves it in `previous/`
  (for a run of several, the folder to move out first). Stopped at its last
  step, its surface or its work is written too.
- A finished run whose timestep does not divide a nanosecond (3 fs) is read as
  finished by `fastmdx resume`; it was a few steps short of its length.
- A metadynamics or steered study may be written in a folder whose name has a
  space; PLUMED refused its paths. A hill cut short by a kill is not read.
- `fastmdx resume` on a study its budget refused said "Nothing to do: the
  study finished". It says that the simulation was not started, and why.
- `setup()`, `simulate()`, `analyze()` and `report()` called on their own use the
  `options` the study was made with, and a setting given to the call wins. They
  left them out unsaid: `FastMDXplora(system, options={"simulation": {"duration_ns":
  5, "temperature_K": 310}}).simulate()` ran the default 2 ns at 300 K. **This
  changes what such a script runs**; a study made without `options`, or run with
  `explore()`, runs as before.
- A study killed before it wrote its Manifest, then resumed, names its setup and
  simulation there, and its report's page no longer says that they were not run. When
  they ran is not recorded, and is said so.
- A stop asked for between "report complete" and the last records of a study is
  acted on once they are written; it left the finished study with no Manifest and
  its page saying "Running".
- A ligand's file that is not there is refused at the check, in New study, a Config,
  `--dry-run`, `check_study` and before a run, for the study, a system of its own or a
  sweep, from Python too; the check passed it, and setup refused it once the run had begun.
- A study of several runs, or one that sweeps `metadynamics` or `steered`, recorded by an
  earlier release with a setting that no run used, is still resumed, analysed and reported.
- The cost's ns/day and what is worth knowing, in New study, the check of a Config and
  `--dry-run`, are of each run as it is given its settings: a system's own block and a
  sweep's values were not read, and nothing was said of the 5 fs one system gave itself.
- The comparison report says which settings its runs were not all given alike, with each
  one's value, where the study does not sweep them: two systems run at 340 and 300 K
  were set side by side with no word of it. A trend is read and plotted within one
  system, at one value of every other swept setting; the first system's lowest value was
  set against the last one's highest.
- Under an answer of the Agent's page that holds a number and cites no record of the
  study: "Numbers here are as I give them, not read from the study's
  records." Not where it was told the number, or looked it up.
- "What would fix it", for a supplied ligand named for no residue of the structure,
  gives the name the structure has, as the refusal does.
- **A metadynamics free energy surface is made of every hill.** It was summed
  as production ended, while PLUMED still held up to its last 45 or so hills in
  memory: a run of 133 hills was summed from 105, and a short one said that it
  had deposited none. Each hill is written as it is deposited (`FLUSH`), so a
  killed run keeps them too, and the crossings are counted over the whole run.
  The surface's record gives the hills deposited (`hills_deposited`), and a
  warning says any that are missing. A surface of an earlier version made
  without hills that are in its `HILLS` says so when it is analysed or
  reported; it is not made again.

## [2.6.1] - 2026-11-16

This release changes the errors a study gives, how umbrella studies are read,
and what is run by default, so numbers, verdicts and refusals can differ from
2.6.0's. A block bootstrap's blocks are three correlation times, not two, and
its resamples' spread is widened by `uncertainty.spread_factor` (about 1.1 on
correlated frames, saved beside each error it widens), so a PMF's band, a
binding free energy's error and interval and a reweighted mean's error are
wider, and a barrier or a bulk tail judged against them can now be withheld,
refused or passed where it was not (the tail's check refused 20 of 600 umbrella
studies, against 46). A binding free energy's 95% interval is the number +/-
Student's t times its standard error, on one fewer degrees of freedom than the
resamples that gave a number, where it was their 2.5th and 97.5th percentiles
(saved beside it). Counted on studies with an exact answer, it held the answer
on correlated frames in 550 of 574 one-series studies (95.8%) and 547 of 579
umbrella studies (94.5%), and on independent frames in 575 of 599. A PMF's
resamples are zeroed at the curve's lowest bin, not their own, and on the 100
sets of `validation.pmf_coverage` its band held the truth in 91.3% of bins,
from 75.5%; the curve sits about 0.7 of its error high, which is said and not
corrected. A slow tail beside a fast decay still gives too narrow an interval
on a mean (it held the answer 92% of the time on 3000 frames with half the
correlation at 66 frames).

Umbrella studies give other barriers and binding free energies. A barrier is a
peak standing above the curve on both sides, judged with the curve's other
peaks as a family, so a curve with none quotes one at most about 5% of the time
by design (counted: a flat turn at 90 frames a window quoted one on 2 seeds in
100), and no direction is claimed for how far it may be off, since the curve's
zero puts a barrier high and the bins' width puts a narrow one low. Along a
distance WHAM solves on a grid eight times finer; the figure and the summary
are W(r) = A(r) + 2kT ln r, zero between the outermost windows' centres; and
the binding free energy's bound state starts at W's minimum there. The binding
free energy is refused where W's well is less than kT below bulk
(`well_depth_kjmol`), or marked marginal within its error of kT, so a free
particle is refused on every seed tried. Its bulk tail is judged against the
resampled curves, the cone's wall in every window with frames inside the
cutoff, a full turn is read on a grid from -pi to pi, and `pmf.json` is written
as strict JSON. `fastmdx report` or `analyze` over an umbrella study saved
before recomputes its record.

More means are withheld. A mean whose frames still trend is withheld when the
trend is large against its own error (about two in five of a slow decay's
means, all of which were called determined before, and a stationary series'
about once in a hundred), and a joined run of three or four segments can now be
called drifting (mean rules version 5), with a note of how large a drift that
few segments could miss. One reader (`statistics.withheld_reason`) decides a
withheld mean on every page, and no error is given beside one; a mean an
earlier version called determined on fewer independent samples than this
version needs reads "not determined" until it is analysed again. Replicas'
spread is set against their predicted error at a factor from how many there are
(2.3 for 2, 2.0 for 3, 1.5 for 10), not a fixed 2. Every study with a solute in
a periodic box is checked against its own images first (`image_check`, unless
it is excluded by name), and a mean whose solute came within the cutoff of its
own image in the frames it uses is noted as possibly biased, its verdict and
error unchanged (`end_to_end` alone withholds its error).

What is run changes. The default padding (`setup.solvent_padding_nm`) is 2.0
nm, not 1.0, so a new study has more water (about twice the atoms for a
10-residue peptide). A bilayer is packed with no lipid in a protein's pores:
the lipids OpenMM's packing would leave in one are removed, with enough from
the other leaflet to make the leaflets equal, and once the bilayer is packed
water is added to the pores they were in where at least 20% of the side-chain
atoms lining them are N or O, so a porin such as 2POR or 2OMF is built with
fewer lipids and with water in its pores (2POR packed on its first attempt with
each of two seeds, where it ran away to NaN on 4 of 5 attempts before). Setup
records `pore_lipids_removed`, `pore_balancing_lipids_removed`,
`pore_waters_added` and `pore_regions_left_dry`, and the methods say so; where
the cleared patch cannot be used (OpenMM's own packing, run on it first, places
its lipids otherwise or cannot be run, or the leaflets cannot be made equal),
the bilayer is packed as before and `pore_lipids_left_in` and the methods say
so. A protein with no lipid in a pore builds as before. `verlet` and
`variable_verlet` are refused, as they hold no temperature, and `brownian`
below the friction its step needs. CHARMM36 runs without the dispersion
correction its file turns off, a force-field list takes its family's cutoff
scheme, and `amber-fb15` runs with TIP3P-FB. Each restraint is held at its own
force constant, a torsion restraint is 2k(1 - cos x), twice as stiff as 2.6.0's
for one k, and a distance, angle or torsion restraint given no target is held
where it is in the prepared structure. `setup.temperature_K` left unset is the
run's temperature. A Config is checked whole before it runs (a system entry's
settings, each swept value, a timestep of 0, NaN anywhere), and a run whose
named analysis failed exits 1. A ligand's pose from the structure is matched by
the file's bond orders, stereochemistry and bond lengths and refused as another
molecule, a stereoisomer no match explains or overlapping hydrogens; its
hydrogens are built from internal coordinates, and setup saves a copy of each
ligand file with its SHA-256. A free nucleobase or N-methyl amide deposited as
a HETATM takes its pose from the structure; a sugar whose C1 is within 2.8 A of
an asparagine's ND2 with no LINK record is read as an N-glycan's first sugar
(1HZH now prepares), and a second sugar near one asparagine is asked about as a
free sugar. `rdf`'s first peak and `coordination_number`'s cutoff are judged
against g(r)'s own scatter and refused where the minimum is not located; `rdf`
and `coordination_number` stop at half the cell's shortest lattice vector, not
half its shortest edge; an analysis handed molecules split across the box makes
them whole first; `bfactor_comparison` and `ligand_rmsf` leave out the
equilibration; and `rmsd`, `cluster` and `dimred` refuse fewer than three atoms
to superpose on.

Clustering clusters at most 5,000 frames by default (`max_frames`), every k-th
frame past them, with the populations said as of those frames, and plans its
memory before it runs, refusing with the stride that fits; a figure the memory
runs out plotting is left out and said. The whole RMSD matrix is saved only
with `save_full_matrix: true`, and the bundle leaves out any matrix past 100
MB. `fastmdx resume` and a study's rounds read a study's state from one
derivation: a study is carried on by one process at a time under its lock, its
process record stamped every 5 minutes, a study whose process is recorded on
another machine or container resumed from here only once its records have been
quiet for an hour, or at once with `--taken-over`, a failed round said failed
(never "Batch complete"), and every stop asked exits 130 unless a run ended in
an error of its own. In a study of replicas, a run whose records are written
again from the start the replicas share has its report written again from them,
so its numbers are those of that start. The docs were checked against the code
(counts, flags, settings and behaviour) and hold no em or en dashes. The GUI
adds one Settings page, a Display size, Compare, a Timeline and a Problems tab,
and reads only inside the study it shows. A study of several runs is shared as
one file, which 2.6.1 or later opens. `threadpoolctl` (2.0 or later) is now a
required dependency. The demo study is not yet published for 2.6.1: `fastmdx
gui --demo` refuses, saying so (code `environment.demo.absent`), and **Open the
demo study** is not shown.

What can break for a 2.6.0 user. A Config 2.6.0 accepted can now be refused,
such as one with a misspelt setting in a system entry, a swept value its
setting cannot take, a timestep of 0 or NaN anywhere, a defaults file that sets
one study's settings, `brownian` below the friction its step needs, or `verlet`
or `variable_verlet`, which are withdrawn; and a study 2.6.0 prepared or ran
can be refused where a ligand's pose from the structure is a stereoisomer no
match explains or has overlapping hydrogens, or where `rmsd`, `cluster` or
`dimred` has fewer than three atoms to superpose on. A new study's padding is
2.0 nm, not 1.0, unless the study or its defaults set it. A bilayer round a
protein with lipids in its pores holds fewer lipids, and water in the
polar-lined pores, so its lipid and atom counts differ from 2.6.0's. A torsion
restraint is twice as stiff for the same k.
`batch.aggregate.CALIBRATION_FACTOR` is removed (`calibration_factor(n)`
replaces it), as are `batch.explorer.COORDINATES_WITH_A_VOLUME`
(`simulation.umbrella`'s `SHELL_COORDINATES` replaces it) and
`mcp.remote_tools.LIST_MACHINES` and `REMOTE_TOOLS`. Clustering no longer
writes `hierarchical_distance_matrix.npy`; `cluster_rmsd_matrix.npz` holds a
map at most 1,000 cells across, the matrix averaged in blocks (`block` saved
beside it), and the whole matrix is written, as `cluster_rmsd_matrix_full.npy`,
only with `save_full_matrix: true`. Past 5,000 frames clustering labels every
k-th frame by default, so `cluster_<method>.dat` has a row per frame clustered,
not per frame: read its `frame` column, not the row number (`max_frames: null`
for every frame). `fastmdx resume` of a study whose process was recorded on
another node or container is refused within an hour of its records' last write
unless given `--taken-over`, so a Slurm or PBS requeue, or a container
restarted on another node, within the hour needs it. Some exit codes change: a
study stopped by SIGTERM or the GUI's Stop exits 130, not 1; a stopping rule's
failed round exits 1, not 0; `fastmdx agent --autonomous`, or a study with a
budget, that stopped or failed exits 130 or 1, not 0; `fastmdx resume` stopped
when asked exits 130, not 1; and a run whose named analysis failed exits 1.
`pmf.json` saves a NaN or an infinity as `null`.

### Behaviour changes

- Along a distance a barrier's rises on W(r) are judged against W's
  resamples, A's moved onto W bin by bin (`summary.resamples_on`). The
  round before judged them against A's, so every departure carried
  2kT ln(r_i / r_j), the family's multiplier came out at 21 to 26 (8 to 11
  at 300 frames) in place of about 3.8, and a 5 kJ/mol escape barrier above
  a 15 kJ/mol well was refused as noise on 5 seeds in 6; it is now given on
  every seed, 18.9 to 20.9 against 20.0. W's minimum for the binding free
  energy is searched between the outermost windows' centres
  (`binding_free_energy(covered_nm=)`, and in the reference checks), so a
  sparse end bin below the first window no longer takes the well and
  refuses the study as holding no bound state; an empty bin in the bound
  range is judged on W against that minimum. The radial `.dat` header says
  where W is zero, and an older record's W is zeroed between the windows'
  centres when read. The console's Barrier line says when only the
  2.5 kJ/mol margin judged it, and otherwise that its error is from
  sampling only and that the curve's zero and the bins' width can each move
  it by about that much: the zero puts a barrier high and the bins' width
  puts a narrow one low (19.43 +/- 0.15 for a 20 kJ/mol escape barrier), so
  no direction is claimed.
- A binding free energy is refused where W's lowest point between the
  windows' centres is less than kT below the bulk reference
  (`well_depth_kjmol` says by how much): the bound range ends where W comes
  back within kT of bulk, so such a curve has none. A free particle
  recombined along a distance, given about -6 kJ/mol before this series
  (its bound range from A's minimum out in bulk), and -7.4 to +0.8 with
  W's minimum searched between the centres alone, is now refused on every
  seed tried; a well 1 kT deep or less is refused with it. The rule judges
  the real curve only, and each bootstrap resample follows its verdict, as
  it does the bulk's: judged in each resample, the weakest resamples of a
  weak well left its interval, and a 3 kJ/mol well's -1.18 kJ/mol came
  over [-2.07, -0.81] from 24 of 40 resamples where it comes over
  [-2.07, -0.35] from all 40. The refusal says there is no bound state as
  this study defines one (W within kT of bulk over the windows' span), that
  a well this shallow does not bind measurably at 1 M, and that longer
  sampling could change the verdict where the depth is near kT. `binding`
  saves the well's depth and its error (`well_depth_error_kjmol`, from the
  depth's spread over the resamples, else the bins' standard errors) on a
  number as well as a refusal. Where the depth is within its error of kT,
  on either side, `well_depth_marginal` is true: the refusal's text says
  the verdict is marginal, and a number is marked marginal. The console and
  the GUI give a kT refusal whole, not its first sentence or clause as for
  other refusals, so a marginal refusal reads as marginal there too, and
  add a line to a marginal number ("The well's depth, ... is within its
  error of kT ..., so the number is marginal: longer sampling could find no
  bound state."). The comparison report gives no binding free energy, as
  before.
- The console warns when more than a tenth of a binding free energy's
  resamples gave no number, since its error is then from the rest.
- Running `fastmdx report` or `analyze` over an umbrella study saved
  before this series recomputes its record, so its barrier and its binding
  free energy can change: a shallow well's binding number moves to the one
  its well gives, a free particle's is refused, and a peak within its
  error is no longer quoted.
- A turn the umbrella windows tile is recombined on a grid from -pi to
  pi, so the seam is the edge between the first and last bins and a
  barrier at +-pi is read across it; the grid was cut where the samples
  stopped, which put the seam inside no bin. A curve given with bins at
  both -pi and +pi reads them as one bin, their mean.
- A barrier is judged with the curve's other peaks as a family: a peak
  must clear 2.5 kJ/mol and its rise's error times the 95th percentile,
  over the bootstrap's resampled curves, of the largest departure of any
  rise from the curve's own over that rise's error (else Sidak's
  multiplier over every pair of bins, on the bins' standard errors), so a
  curve with no barrier quotes one about 5% of the time. Judged one peak
  at a time against twice its error, a flat turn at 90 frames a window
  quoted a barrier on 20 seeds in 20 and at 300 frames on 7 in 20; now 10
  in 100 and 2 in 60. A 2 kJ/mol hump at 90 frames is quoted on 5 seeds in
  14, all at the hump, where 13 in 14 quoted one, two of them elsewhere; a
  20 kJ/mol hump on the seam is given as before (19.5 to 19.9 against
  19.52). A peak that does not clear is refused and named in
  `summary.within_error` (its rise, error, multiplier and what it needed),
  with `summary.barrier_refused` saying why where none is left,
  `highest_kjmol` null with `highest_withheld` where the refused peak is
  the highest point, and `summary.barrier_note` where a lower peak stands.
  `summary.barrier_judged_by` says how the barrier given was judged,
  `summary.barrier_multiplier` the multiplier, and positions carry their
  unit. The console and the comparison report give the barrier in one
  line, or that it was refused and why. The PMF analysis reads an older
  summary again by this rule.
- A binding free energy's bound state starts at the minimum of W(r) =
  A(r) + 2kT ln r, not of A(r), in the integral's cutoff search and in the
  reference checks; the integral is still over A(r). A 6 kJ/mol well at
  0.45 nm had its minimum read at 2.0 nm and its range to 1.64 nm, and was
  given -6.21 kJ/mol against a 12 kJ/mol well's -5.69; now -0.59. Deep
  wells' numbers do not move: on the tests' 20 kJ/mol and 15 kJ/mol wells
  the minimum moves by up to 0.11 nm and the binding free energy not at
  all.
- Along a distance between centres `pmf.json` names its two curves in
  `pmf.curves`: `free_energy_kjmol` is A(r) = -kT ln P(r), which the
  binding free energy and the next study's design read, and
  `potential_of_mean_force_kjmol` is W(r) = A(r) + 2kT ln r at the study's
  temperature, zero at its lowest bin between the outermost windows'
  centres, plotted (faint and dashed beyond them), with the barrier and
  minima read off it (`summary.read_off`). The figure's x axis is r in nm
  (a torsion's in rad), the `.dat` header gives the units and kT, and the
  comparison
  report says which curve the figure is. The coordinates with a binding
  free energy are `umbrella.SHELL_COORDINATES`, one list with those given
  W(r).
- An umbrella study's binding free energy judges its bulk tail against the
  bootstrap's resampled curves (saved in `pmf.json` under `uncertainty` as
  `resample_curves_kjmol`): each point's departure from the tail's mean,
  and the tail's tilt, against the larger of 0.6 kJ/mol and a multiple of
  its own spread over the resamples (Sidak's bound for the points, Student's
  t on one fewer degrees of freedom than the resamples, 2.5% each), so a
  tail truly in bulk is refused by its noise alone about 5% of the time or
  less. On the tests' well at 3000 frames a window, a tail still falling
  by 1 kJ/mol, given a number before, is now refused about seven times in
  ten. With fewer than 20 resamples whose tail is whole, 0.6 kJ/mol is the
  whole allowance and the tilt is not judged, as before; with
  `bootstrap_resamples: 0` the record and the console say so in those
  words. `binding` says which in `bulk_judged` and `bulk_judged_by`, with
  `bulk_tilt_kjmol` against `bulk_tilt_allowed_kjmol`. A resample's number
  is worked out without judging its own tail, so the interval is made of
  every resample that gave a number (`delta_g_resamples`, and the rest in
  `delta_g_resamples_without_a_number`); judged on its own, on that well at
  300 frames a window, 39 of 40 resamples were refused and the interval had
  no width. Where the binding free energy is refused, `derived` in
  `pmf.json` gives no number either (`value: null`, with a note).
- The cone's wall is judged in every window with frames at or inside the
  cutoff the integral uses, over those frames alone, wherever the window
  was centred, where it was judged only in windows centred within 1.25
  times the minimum. A wall that bit inside the cutoff beyond that range
  now refuses the number, naming the windows. A window with frames in the
  bound range and no bias read there (a COLVAR without `cone.bias`, say)
  is named in `cone_wall_not_read_in` and refuses it, as does no window
  sampling the bound range. `cone_wall_judged` gives each judged window's
  mean bias with `frames_inside` and `frames_unread`, and
  `cone_wall_checked_up_to_nm` the cutoff. Every binding refusal past the
  bulk check (the wall, an unread window, a gap in the bound range, the
  reference checks) saves these fields and how the tail was judged. An
  unread window is saved with `bias_kjmol: null` and `read: false`, and an
  infinite wall as `null` with `cone_wall_infinite: true`: `pmf.json` is
  now written as strict JSON, every NaN or infinity as `null`. The wall's
  refusal says that a wider cone means every window runs again, since the
  windows of one study share one cone, and names `fastmdx explore -c
  <config> --force-overwrite`; `--rerun-window` cannot do it.
- Clustering clusters at most 5,000 frames by default (`max_frames:
  5000`): past them, every k-th frame from its start, k the least stride
  that leaves at most 5,000 (every 3rd of 12,000 frames). The stride is
  recorded under `findings.frames` and, with each cluster's frames and
  fraction, under `findings.populations`; each fraction is of the frames
  clustered. The report, the log, the GUI's Conformations section and its
  charts, and the clustering's figures (PNG and SVG) say the populations
  were counted on every k-th frame (the map: that it is of every k-th
  frame) and that `max_frames: null` clusters every frame, the row with
  its image note beside it; the report's `stride` line says the stride
  used. A
  `stride` under the one the cap needs is raised to it, and said;
  `max_frames: null` leaves the frames to `stride`, every frame at its
  default. The memory check is of the frames clustered, and a
  refusal's stride is never under the one the cap chose. In `fastmdx
  analyze`, 3,000, 6,000 and 12,000 frames of the tests' alanine chain
  clustered 3,000, 3,000 and 4,000 frames, peaking at 212.9 to 217.2 MiB
  against 214.6 planned and 376.0 to 381.2 against 381.5 (Python 3.10,
  3.11 and 3.13). A biased run's reweighted populations weight each frame
  clustered by its own weight, at the cap's stride or one of its own.
  `docs/gui.md` counts the new setting: 381 analysis options.
- A joined run of three or four segments can now be called drifting
  (`analysis.sampling.drifting`, `drift_test:
  slope_against_errors_and_scatter`): with each segment mean placed at the
  centre frame of the frames it averages, the means' slope must stand
  against their own errors, with a line consistent with them, and against
  their own scatter about the line (Student's t on k - 2 degrees of
  freedom); the permutation test could not reach 0.05 below five segments.
  Analyses read the joins a loaded trajectory records, so a mean whose
  segments drift is withheld (mean rules version 5), and its record saves
  the refusal's code (`withheld_code`). Offsets between segments larger
  than their errors, in no order, are not read as a trend (judged against
  the errors alone they were in 12% to 40% of runs); at three segments a
  real trend is called less often than at four (counts in
  `docs/short-segment-drift.md`). The drift test for five or more segments
  is as before, but analyses now apply it to their saved means too, so a
  saved mean of a joined run of five or more segments can be withheld as
  drifting; and a run withheld before for a segment whose correlation is
  not resolved, or that drifts within itself, may now say `drifting` where
  that leaves three or four segments to test. A drift refusal leads with
  its verdict, p and remedy; one of means that step back says "trend ...
  not one way at every step", not "move in order". At three or four
  segments a pooled mean's error is still qualified where the means
  scatter more than twice what their errors predict, and said not to
  establish stationarity only where that scatter stands against its
  chi-square at 0.05.
- A mean withheld as drifting between a joined run's segments is said so:
  the report's Convergence table says it has not equilibrated (it said
  "yes" and passed the check, reading only the words "still drifting"),
  with a finding giving the refusal and its remedy; the Overview's card
  leads with the verdict, its p and the remedy, and its lead names the mean.
- Where three or four segment means stray from a straight line by more than
  their errors allow, the drift test is decided by the means' own scatter
  about the line; it returned p 1 there and pooled a large monotone drift
  (a real run's temperature, 177.8, 185.4, 186.6 and 192.6 K over errors of
  0.5 to 0.7 K, is now called, p 0.024). Only four-segment counts move
  (`docs/short-segment-drift.md`). Fitting the means against their centres
  in time is a trade: a steady drift over unequal segments is called more
  often (206 against 0 runs of 1,000 by index for 500, 500 and 4,000 frames),
  a drift levelling off with a long last piece less often (336 against 710
  for 1,000, 1,000, 1,000 and 5,000 frames, where 519 means are pooled as a
  lower bound against 149).
- A drift refusal says how many segments it tested and which it left out
  and why, those left out for one reason together, and gives its amounts in
  the quantity's unit to two figures, as the note beside a mean does (it
  said "+13.92" beside "about 410 kJ/mol"); two segments that disagree are said not to tell a drift from
  offsets (they were said "not drift").
- A mean of a joined run whose test for drift between segments ran on
  three or four segments without calling drift says beside its verdict, as a
  sentence, how large a steady drift that few could miss, in its own units
  first segment to last, and what that is reckoned from: X times the error
  of the tested segments' pooled mean, X worked out when the record is
  written for their own errors and centres in time (the smallest drift the
  rule calls in 80% of 10,000 simulated sets, a fixed seed: 41 for three
  equal pieces, 16 for four, 69 for pieces of 500, 500 and 4,000 frames),
  multiplied where the means scatter about a straight line beyond their
  errors by the root of that scatter as the rule judges it, to the one
  decimal the note says, with how few means it was estimated from (per
  record, an approximate range from a random sweep of layouts in
  `docs/short-segment-drift.md`, not a bound: a drift as large as the figure
  is called in about 89% to 100% of runs at three segments and 71% to 100%
  at four, and goes unseen though said seen in up to about 1.8% and 6.2%,
  lowest at three where the middle piece is far the most precise and at four
  where the first or last piece is far the least precise, the means
  scattering beyond their errors and the scale estimated from one or two
  degrees of freedom; its record saves `drift_unseen`). Said also where the joined summary was withheld for a
  segment whose correlation is not resolved and the mean stands, with the
  segments tested and those left out; where fewer than three could be tested,
  that drift between them was not tested. On the Overview's card (a line of
  its own, whole), the Analysis page, the report, Compare, the Agent's
  citation chips, its answers and its own context, after a full stop as a
  sentence (the Agent's records answer, the Analysis page's convergence
  panel and Compare of two studies said "; With 3 segments").
- Compare of two studies carries a mean's drift note apart from its image
  note, as the runs compared do: the drift note with its own mark (‡) and a
  line of its own under the table, for every mean there, each analysis's
  (RMSD) included, and in the Agent's text of the two compared; the image
  mark (†) and the sentence that a resolved difference "may be biased by the
  solute's own image" only for an image note. It marked a temperature's
  drift note as an image note and said so of a resolved difference where no
  mean had one, and gave no drift note beside an analysis's mean.
- On Compare of two studies the sentence that a resolved difference "may be
  biased by the solute's own image" follows the image notes (†), before the
  drift notes (‡), where it read as said of a drift note; a mean with both
  notes has its hover text joined with one full stop ("image.. With" was
  said), and its marks stay beside it, never on a line alone.
- The drift note's figure is worked out from the unrounded pooled error, so
  it does not depend on the quantity's units (from the error to two figures
  it moved by up to 5%: an error of 1.0499 said 1.0 gave a figure 4.8%
  below its layout's 80% point), and the note says the error to two
  figures, or to three where two would not multiply out to the figure as
  said (more in the few notes where three would not either), so the count,
  the scale and the error said multiply out to it: "about 55 K (42 times
  ... 0.37 K, times 3.5)" read 42 x 0.37 x 3.5 = 54.4, and now says 0.373 K.
- A record's drift figure is found by doubling the size of drift and then
  halving the bracket, not one size at a time from 1: the same figure on
  every layout in `docs/short-segment-drift.md`, in about 12 sizes read
  for 41 where 41 were read, and 16 for 135 where 136 were.
- The Agent's and the GUI's answers to whether a study ran long enough and
  what would strengthen it name a mean drifting between a joined run's
  segments and its remedy, a longer run of no length a record gives, by the
  record's code; they said no figure was recorded and that analysing again
  records it.
- The report's "What would support it" names the means drifting between a
  joined run's segments with their remedy, and its first paragraph gives an
  extended study's joined length and pieces, or, where a piece is outside
  the study's folder, its temperature and that its length is not said there.
- A mean an earlier version recorded as determined on fewer independent
  samples than this version determines a mean on reads "not determined",
  with why and that analysing again records this version's verdict, on the
  Overview, the Analysis page's table, its card and the convergence panel
  alike (`analysis_overview.too_few_by_these_rules`). The card said "too
  few to determine the mean" beside the Overview's "Determined".
- Whether and why a mean is withheld is read by one reader
  (`statistics.withheld_reason`) everywhere a verdict or an error is shown:
  the Agent's citation chip and the records text it reads, the report's
  findings, Convergence table and Methods, the Analysis page's figure (no
  band and no error), Compare of two studies and of a study's runs, the
  runs backing a spread, and the written comparison. A mean an earlier
  version called determined on fewer than 10 independent samples was given
  with its error in each.
- Where that reader withholds a mean, no error is given with it either: the
  written comparison's cell, its CSV (`<analysis>_standard_error`) and trend,
  and the replicas' rows (`standard_error`, `error_as_a_replica`), so the
  replicas' predicted error, and Compare of a study's runs, are from the runs
  that gave an error of their own. A mean an earlier version called
  determined read "0.0090 ± 0.0012 \*" beside "\* Not determined", and its
  error entered the prediction.
- The thermodynamics figure on the Analysis page plots no error for a mean
  that reader withholds, and its note says it is not determined, as the
  table beside it does.
- The Agent's records answers decide whether every mean is determined from
  the Overview's counts, not from the words of the sentence counting them:
  "By its records, yes" was said beside "none of the production's 4
  thermodynamic means is determined".
- A mean this version withholds that its run called determined is said so:
  the written comparison's footnote and the replicas' sentence say this
  version withholds it (they said the run found it not determined), and the
  report's findings line says "Not determined", giving the sample count
  once.
- The Analysis page's results table, and its Download, give no error beside
  a mean not determined (`analysis_overview`, `error`): the CSV gave
  0.0010 nm beside "Determined: no" for a mean this version withholds.
- The Analysis table's independent samples are said by the one rule every
  page says them by (`statistics.independent_samples_whole`): 9.5 read 10
  beside a reason saying fewer than 10.
- A figure an earlier version plotted with the error of a mean this version
  withholds (an analysis's own figure, the thermodynamics' bars, the summary
  figure's panels) is said so under it in the report, in its caption in
  `dashboard.html` and on its slide, with "Analyze again to plot it again"
  (`analysis_overview.plotted_since`). The report written by this version
  embedded `rmsd.png` with "0.0078 ± 0.0010 nm" and its band beside its own
  "not determined". The slides' findings say a mean not determined so; it
  was given bare.
- The Report page showing a report an earlier version wrote says above it
  how many of its means this version withholds, and to write it again
  (`withheld_since`). The report saves the rules it judged its means by
  (`mean_rules` in `records_read.json`).
- The Overview's lead and the Agent's "What they need, every mean withheld
  counted" count the means this version withholds that an earlier version
  called determined, and say to analyse again for them.
- The replicas' sentence no longer says a run "did not determine its own
  mean" of one its run called determined ("1 of the 3 replicas' means,
  which its run called determined, this version withholds ..."), and the
  written comparison marks a mean this version withholds with its own mark
  (‡) and footnote, apart from one its run withheld (\*).
- The Agent's citations (`cites`) give `value` alone and the image note in
  `noted`; the chip says the value, its verdict, then the note on a line of
  its own, left-aligned where it wraps. "Not determined" followed the note,
  as if said of the image.
- In a study of replicas, a run whose records the study writes again from
  the start the replicas share (after its report, at the study's end, by
  the stopping rule or by `FastMDXplora.compare()`) has its report written
  again from those records. Seed 1's report said 0.07415 nm over all 100
  frames while its record said 0.0799 nm over frames 38-99. Which reports
  are written again is decided by content: each report saves the shared
  start of each mean it read (`report/records_read.json`), compared with
  the records as they end. The runs are the study's own, from its
  manifest; a run folder linked in from outside the study is not written
  into. Inside the stopping rule's rounds each run's extension no longer
  writes the other runs' reports: each is written again once, after the
  last round.
- A run's report written again by its study records the report alone, and
  marks it written again (`written_again` in the manifest): a run given
  `simulation.setup_from` was recorded as set up again, at the time of the
  report. The study's timeline places the last round before the reports
  written again after it, for a study of replicas as for one of one run.
- `fastmdx resume` says the study's production once carried on, as the
  methods give it (a variable-step run's by its clock): `production_done_ns`
  in its JSON is that, with `production_done_source`, and
  `production_done_before_ns` what the checkpoints held before it ran. It
  said 0.004 ns of a study that then held 2,000 + 6,000 steps. With
  `--json` the answer is the one line on stdout, the runs' progress on
  stderr, the console log's lines and what MDTraj's DCD plugin writes to the
  descriptor included.
- An extension's `checkpoint_interval_steps`, set beside `extra_ns`, is the
  interval its piece writes checkpoints at, from the command line and from
  Python; `fastmdx resume` carries a stopped piece on at the interval it
  asked for. The study's own was used (`segment-001.yml` recorded 10000), so
  a piece of 6,000 steps wrote none and a stop lost all of it.
- The methods name the study a run started from by the folder of the
  checkpoint it read, and the study the checkpoint's record says wrote it
  only where that path is no study's (a study copied from `csG` to `csKc`
  and continued from the copy was said to start from `csG`); a Windows path
  and `~user` are read on any machine. They say "no minimisation or
  equilibration was run" only where both stages are known to be 0, not
  where their lengths are not recorded. Where no live status gives the first
  piece's platform, the study's `fastmdxplora.log` does; where its live
  status or log is linked out, its platform is "not read", not "not
  recorded"; two pieces are "segment-001 and segment-002".
- `rmsd`, `cluster` and `dimred` given fewer than three atoms to superpose on
  (alanine dipeptide's one alpha carbon, named in `include`) are refused
  (`analysis.selection.arity`), naming the selection that works here and how
  many atoms it matches. On one atom every RMSD read 0 and clustering found
  one cluster, said as results, while `dimred` said there was nothing to
  decompose.
- The line said of a run that starts from velocities assigned at another
  temperature reaches the run's manifest notes, is a warning in the live
  events, and prints once on the terminal, not twice.
- Comparing one study across environments treats `setup.random_seed` as
  environmental where setup chose the seed itself in every run (`random_seed.drawn` in
  its record), and as the study where the study gave it. The key it
  named before, `seed_source`, was written by nothing.
- A pose taken from the structure says the two files list the ligand's
  atoms in different orders only where they do, element by element and
  bond by bond. A phenyl turned over by its symmetry, from files that list
  the atoms alike, was said to be another order.
- A run with `minimize: false` whose prepared system's velocities were
  assigned at another temperature (a `setup_from` run at 330 K from a system
  prepared at 300 K) keeps them, as a run without minimization keeps its
  own setup's, and its log says so, with both temperatures.
- `setup.temperature_K` left unset is the run's `simulation.temperature_K`,
  so a study at 310 K, from its own block, a folder's defaults, a system
  entry or a sweep value, assigns its starting velocities at 310 K and not at
  300 K. The run's `resolved_config.yml` records the value and where it
  came from; a value the study sets is kept. Setup called directly through
  Python without either falls back to 300 K and says so.
- The Compare page prints each mean, error and difference from the route's
  strings (`statistics.with_its_error` and `four_figures`), not its own
  rounding: 1,234.5 ± 1.2 read "1234.5 ± 1.2" and 1.0625 ± 0.012 read
  "1.063" where every other page reads "1.062". An error below a millionth
  reads to its two figures (0.00000150 ± 0.00000025), as on the other
  pages, not in powers of ten; the replicas' factor and their spread's
  ratio to their own errors read to two figures, grouped (1,400), and a
  cell's own error in its hover title to the cell's places, or to its own
  two figures where those are finer, never as zero.
- A study of replicas sets their spread against the error the runs
  predicted at a factor from how many there are, the upper end of the 95%
  interval of a standard deviation from n values
  (sqrt(chi2_0.975(n - 1) / (n - 1)), rounded up to two figures: 2.3 for 2,
  2.0 for 3, 1.7 for 5, 1.5 for 10), which the spread passes by chance in
  2.5% of studies or fewer,
  not a fixed 2 said as "the factor of 2 that ten replicas can resolve"
  whatever their number; `comparison_report.md` and the Compare page say
  the factor and the number (`spread_against_own` saves both, `factor` and
  `replicas`). `CALIBRATION_FACTOR` is replaced by `calibration_factor(n)`.
- `statistics.four_figures` keeps a value's trailing zeros: 1.0004 nm reads
  "1.000 nm", not "1 nm", and 1.5 with no error "1.500".
  The Compare page gives a mean with no error the same way.
- A PMF's bootstrap resamples are each set to zero at the curve's lowest
  bin, not their own, so the band's middle sits on the curve (+0.01 of its
  error, from 0.47 above it) and the band has no width at that bin. On the
  known profiles of `validation.pmf_coverage` (seeds 1000 to 1099, 200
  resamples) the band holds the truth in 86.4% of bins, from 75.5%, and
  86.2% between the window centres, from 74.7%; the mean gauge does not
  move (89.5%). `pmf.json` says where the band is zeroed
  (`pmf.uncertainty.zeroed_at`), how many resamples had nothing in that bin
  and were left out (`pmf.uncertainty.resamples_left_out`), and that the
  curve sits about 0.7 of its error high (`pmf.uncertainty.zero`; 0.8 as
  first counted, before the bootstrap's blocks were widened), with no
  direction claimed for a barrier (`summary.barrier_zero`); that offset is
  said, not corrected. A barrier's two-error gate reads the new errors.
- `validation.environments` reads the input structure's SHA-256 from
  `setup/setup_parameters.json` (`input.structure.sha256`), where setup
  writes it; it read `manifest.json`, which does not carry it, so the
  digest was never checked. Its record's `what_is_not_compared` no longer
  says the dynamics seed leaves solvation unfixed: the preparation is
  seeded by `setup.random_seed`.
- Where a ligand's pose is taken from the structure, only three things now
  refuse: another molecule (the residue's heavy-atom graph is not the
  file's; `setup.ligand.atoms_unmatched`, the atoms named, where it was
  `setup.ligand.pose_unavailable`), a stereoisomer no match explains (an
  enantiomer, a diastereomer, the other of E and Z;
  `setup.ligand.stereo_mismatch`, the atoms named, and whether bond
  lengths took part, with the lengths that did), and a hydrogen still
  within 1.0 Å of an atom three or more bonds away after its rotor's scan
  (`setup.ligand.hydrogens_overlap`). The first was refused before too; the
  other two were prepared as the file's molecule. How far a deposit's bonds
  lie from the file's, the worst H-X-Y angle and the closest contact are
  recorded, never refused: a deposit's bonds lie up to 0.2 Å from an ideal
  component's, and a flattened sugar C1' (Ap5A in 1AKE) leaves its hydrogen
  no place that keeps the file's angles.
- Of the heavy-atom graph's matches, setup takes the one the file's
  chemistry says: first those tied best on its bond orders, then of those
  only the ones agreeing with its stated stereochemistry, then the best on
  its bond lengths, the 1-3 distances and the fit. Each bond is held to one
  length for its symmetry class (the mean of the file's lengths over the
  class, ideal ones with resonance for a flat file), so a molecule's own
  symmetry costs nothing. Two matches that expect lengths e and e' of a bond
  are tied where their scores differ by no more than 2 |e - e'| x sigma
  summed over the bonds they expect differently, sigma the copy's own noise
  on a bond: 0.025 Å, or for a copy clearly worse (over twice that) its own,
  read against typical lengths for each bond's elements, order and
  hybridisation over the bonds no tied match lays another order on: from
  eight or more their RMS departure, the largest left out; from four to
  seven the spread about their median departure, so neither one bond of
  another order nor a copy stretched as a whole sets it; under four, as
  read. A conjugated bond between two sp2 or sp atoms counts only where
  the others are fewer than four, then every one, against the nearest of
  its single, 1.5 and double lengths, and a read mostly from them only past
  three times 0.025 Å. A bond whose length fits another order past once a
  first read is left out of the conjugated bonds read and of the read
  another molecule is held to, so a misfit does not raise the noise that
  hides it (alpha-terpinene's file on a gamma-terpinene copy 0.02 Å off in
  each coordinate read 0.064 Å, the right file 0.025). 5TED's shikimate, its ring 0.05 to 0.16 Å off any
  order, is held to 0.12 Å; 5TG4's stretched glyceraldehyde is still
  decided. It is recorded as `bond_noise_nm` and said in the line. A C=O
  and a C-OH swapped are told apart only where a good deposit's two C-O
  differ by more than about 0.05 Å. A bond longer than any bond of its
  elements has (a C-C of 1.73 Å) and a metal's coordination (any element the
  covalent table lacks counted as one) are left out of the score, the other
  bonds still deciding; a bond shorter than any (1T5E's C-O of 0.97 Å)
  leaves the swap that changes its order undecided. Matched by the fit
  alone, a ketone's C=O went on an alcohol's C-OH and a vinyl on a propyl;
  with the stereochemistry first, a swap of two arms differing only in bond
  order (a CHO and a CH2OH, a vinyl and an isopropenyl) turned the centre
  over and placed the wrong isomer: 4-epi-shikimate on shikimate's deposits,
  L-glyceraldehyde on D-glyceraldehyde's, limonene's enantiomer. These are
  refused (`setup.ligand.stereo_mismatch`) wherever the deposit shows the
  bond orders. Where it does not (glyceraldehyde on 4PTN chains A to C,
  shikimate on 1ZUI), a tied match that agrees is placed, the record saying
  the structure did not decide which arm carries the double bond, with the
  bonds whose order differs, their lengths and which the file calls double
  (`bond_orders_undecided`; a carboxylate's or phosphate's oxygens left to
  `assigned_within_noise`), and that the other isomer fits too, or that the
  lengths lean to it, within the copy's noise, where its match scores
  better. A meso
  compound, a trans-1,4-cyclohexyl drug or a sugar dimer is placed as
  itself, from an ETKDG file and under a deposit's noise too. A stated
  centre the pose puts on a flat atom (an sp2 one) disagrees only where
  another tied match lays fewer stated centres on flat atoms; otherwise it
  is recorded "not judged: the structure models this atom flat"
  (`modelled_flat`), and the ligand placed. A bond every tied match lays one
  order on, whose deposited length fits another order past twice the copy's
  noise while a carbon of it has that order's shape (three heavy
  neighbours: flat for a double bond where the file has it tetrahedral,
  tetrahedral for a single where the file has it flat; two, outside a ring
  of five or fewer: the angle between them, flat over 118.3 degrees, the
  99th percentile of 391 sp3 CH2 angles in 74 clean CCD-restrained deposit
  copies of 44 components, and tetrahedral under 114, the lower of 114 and
  the 1st percentile of 340 sp2 angles in 77 such copies, 116.9, where it
  was 113; between, the angle decides nothing and the ligand is placed as
  stated, the bond and the angle said: "C1-O1 1.42 A fits C-O, the file
  has C=O; C1's angle 116 degrees does not tell", 1U0G), or a C=C of the file beside
  a C-C both fitting the other order in every tied match, or such a bond
  in every tied match, each on another like bond, where the tie turns no
  centre (1-hexene's file on hexane's deposit), is another molecule, refused
  (`setup.ligand.atoms_unmatched`) with what the deposit shows by the
  structure's names ("Its C4-C5 is 1.31 A, a C=C, where the file has C-C,
  and its C5 is flat"), that its geometry and validation report be
  checked, and how to go on: another deposit, the deposited molecule's own
  file where the residue is named for another, or `ligand_pose: file`,
  which the refusal says applies to every ligand of the study and needs
  each file's coordinates in the binding site; its fix line names
  `setup.ligand_pose`. Refused so: an alcohol's file on its ketone's
  deposit, retinal's on 1KT6's retinol, DHT's on testosterone's and on
  1I37, labelled DHT but modelled with testosterone's ring A,
  testosterone's on DHT's, a 5-ene steroid on 3S79's 4-ene, p-menthene on
  limonene, alpha- on gamma-terpinene, an alkane's on its alkene's,
  1-hexene's on hexane's, 3NNT's and 5JXZ's deposits. A C=N against a C-N
  is said, never refused: the other redox form where the carbon's
  hydrogens change with it (an amine and its imine), else another
  protonation, tautomeric or redox form (3HEC's imatinib). Where no shape
  confirms the length, the ligand is placed as stated, the bond said
  ("C15-O1 1.43 A fits C-O, the file has C=O"; 2HRE's vinyls 1.52 Å long,
  DHF's file on folate's 4PSS, 6V87's hydroxytamoxifen, C8-C7 1.49 Å),
  and so is one every tied match lays on a like bond (1-pyrroline's C=N
  on pyrrolidine's either C-N, tolazoline, 1,4-dihydropyridine on
  piperidine, clonidine's tautomers): all were verified. A length past
  the midpoint by less than the noise is said where a carbon has the other
  order's shape past any right ligand's ("C6-O1 1.33 A leans to C-O, with
  its C6 tetrahedral as in C-O"), or leaning to the other tautomer at an
  aromatic ring's C-OH laid short or beside a bond of its carbon leaning
  the other way, a carbon a double bond makes flat that
  the deposit bends under 114 degrees is said where its bond is longer
  than a double's by more than the noise (not 1O61's 1.23 A C=O), a
  length leaning at an open-chain carbon whose angle lies in that band is
  said with the angle, and
  a length past even the other order's is said too. A terminal C=O or
  C-OH at a carbon flat in both, beside an atom that can give or take the
  hydrogen, or a pair beside each other that moves one, is the other
  tautomer (warfarin, the pyridones, an enol and its ketone), and an
  aromatic bond whose length fits a single is the other redox or
  tautomeric form only beside another of its ring that does at an atom the
  deposit has tetrahedral (folate's file on DHF's 6CXK), or the ring of
  four or five that holds both read as reduced by its puckering (a torsion
  over 20 degrees) or, in a five-ring of C, N and O, by the shared carbon's
  angle under 106 degrees (indole's file on indoline's deposit, furan's on
  THF's); a saturated ring fused to it says nothing of it
  (dihydropyrrolizine's N). In a ring laid flat, two such bonds at an atom
  of two heavy neighbours, each past twice the noise, are said as lengths
  only ("the deposit lays its ring flat"), and at an atom of three (3FO7's
  and 2BXK's indomethacin, 6C9F's staurosporine) not at all: one long bond
  of a ring (NAD's adenine on 4MDH, 1HA2's phenyl) is not. No note names an
  order the atoms cannot take: none across an O or N bridging two
  phosphorus atoms (FAD, GNP, ANP), past an atom's valence (a sulfonyl's
  C=S), at a carboxyl's carbon, at a stated centre the deposit holds
  tetrahedral (1SQN, 1O86's C4), and no triple bond (1BKF's C=C laid 1.11
  Å). These are recorded as `bonds_fitting_another_order`. A carboxylate's,
  phosphate's or sulfonate's oxygens are left out. Setup's stereochemistry
  record and the line it returns name each centre taken from the file, modelled
  flat or held within noise, by the structure's names, and count it apart
  from those that agree with the pose. A phosphate's P, whose handedness is
  only which of its oxygens is which, is not counted, so ATP and NAD are
  placed. A terminal group whose giving the deposit leaves within its noise,
  by the same rule and the copy's noise (a P=O and a P-OH deposited 1.52 and
  1.54 Å, as in CoA on 4EA7), is recorded (`assigned_within_noise`), with
  each oxygen's deposited length and which carries the double bond; a
  carboxyl's, phosphate's or sulfate's oxygens are held to ideal lengths for
  =O, -OH and -O-, not to a weak force field file's (UFF's P-O- 1.69 Å).
- `ligand_pose: file`, where the structure holds a residue of the
  ligand's name, warns in the log, the line and the setup record
  (`warning`, with `from_the_structure_s_residue_nm`) where the file's
  coordinates lie more than 10 Å from that residue's centre: retinal's
  ideal file on 1KT6 started 62 Å from the site without a word.
- Interchangeable terminal atoms (a CF3's F, a tBu's methyls, a PO3's or
  SO3's O) are given to the structure's by their bond lengths, then their
  1-3 distances, then position, not searched; every match of the rest is
  ranked, where the first 256 were. Phytate, sucrose octasulfate, suramin,
  BArF and hexakis(CF3)benzene are placed in under a second.
- A ligand's hydrogens are built from internal coordinates: the file's X-H
  length and H-X-Y angles in the frame of its own atom's bonds, a methine's
  carried with its three neighbours, and laid opposite their bonds where the
  match gives two alike arms (a piperidin-4-yl's, a cyclopentyl's) the other
  way round from the file's: carried, it went through its carbon, every
  H-C-Y 72 degrees (crizotinib, 9-cyclopentyladenine). One rotation for the
  whole molecule left an N-methyl's H-C-N at 76 degrees and ATP's P-O-H at
  24. A file with no extent in z (a 2D depiction, whatever its bond lengths)
  or whose X-H no bond is gets ideal hydrogens, a methine's laid equally
  inclined to its three bonds (laid opposite their sum, it sat 77 and 140
  degrees from two of 1VID SAM's C1' bonds), an imine's =N-H on the side the
  file gives it, and its stereochemistry from its stereo flags only; its
  drawn lengths never judge a deposit. At a stated centre the deposit models
  flat or holds within noise, the hydrogen is laid on the side the file's
  handedness gives: it took the side the deposit's lean gave, so a cis
  diol's file on a flattened trans deposit was built trans. At one with no
  hydrogen (a sulfoxide's S, SAM's sulfonium) its terminal neighbour is laid
  on the file's side, said and recorded (`reflected_to_the_file_s_side`);
  with none, and at a stated double bond held within noise on the other
  side of square, the ligand is refused (`setup.ligand.stereo_mismatch`),
  the lean said as a share of a tetrahedral centre's and the double bond's
  stated arms named. A stated double bond the deposit lays truly single (a
  carbon of it with two heavy neighbours bent under 114 degrees and its
  length past the midpoint to an sp3 single by twice the copy's noise, or a
  tautomer's, its length nearer a conjugated single's beside a C-OH or C-N
  laid at a double's) is "laid as a single bond, its E or Z not judged",
  left to the bond's own note, the simulated isomer following the
  deposit's geometry: acetylacetone's enol file on its keto deposit is
  placed as the other tautomer, where it was refused as another
  stereoisomer. A planar C=C a little long, or at a bent carbon, is still
  judged (a stilbene at 1.48 Å, 1KT3's 9-cis retinol, 4PMF's curcumin).
  Both were placed as deposited and relaxed to the other isomer, said
  "placed as stated". A rotor that
  comes within 1.5 Å of an atom is turned: an sp3 one to its clearest
  torsion, a planar one (an amide's NH2, a vinyl's =CH2, an amidinium's)
  only between its two in-plane positions; an imine's =N-H, whose two are
  its E and Z, is left as the file has it and recorded crowded
  (`kept_crowded`). For a flat or roughly built file the worst hydrogen
  angle is recorded against the ideal for the atom's hybridisation
  (tetracycline's C4 hydrogen on 2TRT, 16.5 degrees from tetrahedral), not
  the file's own angles.
- A structure whose ligand residue carries hydrogens is matched on its heavy
  atoms; it was refused as another molecule.
- A free nucleobase or N-methyl amide deposited as a HETATM (ADE, URA, CYT,
  GUA, THY, NMA) is found under its deposited name, so its pose comes from
  the structure (2QES, 4WPL); read under MDTraj's polymer names, it was not
  found and the file's pose was kept without a word.
- Setup keeps a copy of each ligand file in `setup/ligands/`, and the setup
  record keeps, for each ligand, the copy's path and SHA-256, the file it
  came from, where its pose came from, the mapping of its heavy atoms to the
  structure's, the stereochemistry checked, the worst bond and the
  hydrogens' worst angle and closest contact (`ligand_poses`).
- `validation.ligand_mapping.check_ligand_mappings` says "does not agree" of
  a prepared ligand whose atoms lie on others than the file's bond orders
  say, by setup's tie, whether its mapping was recorded or found again (only
  the found one was held to its bonds), of one with a hydrogen inside its
  own atom's bonds (every H-X-Y under 90 degrees), which it called verified,
  and of one whose hydrogen at a stated centre lies on the other side from
  the file's handedness, which it read from the deposit's heavy atoms alone,
  and of one whose stated centre without a hydrogen, or stated double bond,
  lies within noise on the other side. A ligand whose centre the structure
  did not decide, models flat or holds within noise, or one of whose bonds
  has another order's length, is "placed as stated", naming the centre (a
  double bond once, as a bond) by the structure's name and the lengths,
  that the other isomer fits too where a match lays it, a terminal atom laid
  on the file's side with how far it was laid from its deposited place, to
  which the check holds it (it was left out of the deviation), and the
  copy's noise where it is over 0.025 Å, which alone now makes a ligand
  "placed as stated" rather than verified; setup's record names them by
  the structure's atoms too. One with a hydrogen
  more than 30 degrees from ideal "agrees, with a hydrogen N degrees from
  ideal at X"; all were "verified ... agree with the pose".
- The methods paragraph gives a variable-step run's production by the run's
  own clock (its final state's time, else its energy log's row at its last
  checkpoint), each piece's summed for a study carried on in pieces, and its
  equilibration in steps; it gave steps times the timestep, 4 ps for a run
  whose clock read 3.28 ps. `recorded_stage_lengths` gives such a summed
  production no steps beside it, the first piece's as `first_piece_steps`.
- A binding free energy's 95% interval (`delta_g_confidence_kjmol`) is the
  number +/- Student's t times its standard error, on one fewer degrees of
  freedom than the resamples that gave a number (2.02 standard errors with
  40). It was the resamples' 2.5th and 97.5th percentiles, about 1.77
  standard errors either side with 40, which held the exact answer on 931
  of 1023 umbrella studies of wells with an exact answer (91.0% +/- 0.9%);
  the t interval held it on 976 (95.4% +/- 0.7%). Those frames were
  independent: on correlated frames (not umbrella studies but AR(1)
  series of 30000 frames, rho 0.9, on a 12 kJ/mol well; blocks of 26 to 48
  frames, median 31) it held it on 527 of 574 (91.8% +/- 1.1%), the
  standard error running about 10% low, likely from the block length rule
  (`BLOCKS_PER_CORRELATION_TIME`), which t does not correct and nothing
  flags. The percentiles are saved
  beside it as `delta_g_percentile_interval_kjmol`, and the multiplier,
  degrees of freedom, level and method as `delta_g_confidence_multiplier`,
  `delta_g_confidence_degrees_of_freedom`, `delta_g_confidence_level` and
  `delta_g_confidence_from`.
- The console and the GUI's answer from the records say a binding free
  energy's 95% interval (`95% interval:   -10.9 to -9.8 kJ/mol`), or why
  there is none (`delta_g_no_interval`); they said only the number +/- its
  standard error, and a bare number where there was none. A record from
  before the interval was t's reads as it did.
- A block bootstrap's blocks are three correlation times (`ceil(3g)`), not
  two, and its resamples' spread is widened by `uncertainty.spread_factor`
  (about 1.1 on correlated frames; saved as `spread_factor` beside a PMF's
  band, `delta_g_spread_factor` in `binding`, and `spread_factor` beside a
  reweighted mean's error): a block
  misses the correlation reaching past its ends, and the resamples are
  centred on the run's own mean, which at 2g put a correlated series'
  standard error 11% to 13% low. On AR(1) series (rho 0.5 to 0.98, 3000 to
  30000 frames) the 95% interval on a mean held the answer 92.6% to 95.7%
  of the time, against 88.9% to 93.4%. A binding free energy's interval on
  correlated frames held the exact answer on 550 of 574 one-series studies
  (95.8% +/- 0.8%; 527 before) and 547 of 579 umbrella studies (94.5% +/-
  0.9%; 508 of 554 before); on independent frames, 575 of 599 (576
  before). Every bootstrap moves: a PMF's band and its resampled curves, a
  binding free energy's error and interval, and a reweighted mean's error,
  whose blocks and widening follow the slower series' g
  (`weighted_uncertainty(inefficiency=)`, which refuses a g that is not a
  finite positive number). A barrier and the tail are judged against the
  wider spread, so a marginal barrier quoted before can now be withheld as
  within its error, and a tail can be refused or passed where it was not:
  flat turns quoted a barrier on 2 of 100 seeds at 90 frames (10 before)
  and 1 of 60 at 300 (2 before), and the tail's check refused 20 of those
  600 umbrella studies (46 before). The PMF band on
  `validation.pmf_coverage`'s 100 sets held the truth in 91.3% of bins
  (86.4% before), and 94.2% in the mean gauge (89.5%); a curve zeroed at its
  lowest bin sits about 0.7 of its error high, said as 0.8 before. One
  factor serves every window, the largest that the windows resolving their
  correlation time need; a window too short for its blocks is widened about
  1.2 at most and is a floor, as before.
  `correlation_resolved` and the floor are unchanged. A slow tail beside a
  fast decay still reads low: 92% on 3000 frames with half the correlation
  at 66 frames.
- The console and the GUI say an interval whose error is a floor
  (`delta_g_uncertainty_is_a_floor`) as that interval "or wider (a window
  is too short for its correlation time)"; it read as a plain 95% interval.

### Fixed

- Setup: a bilayer is packed with no lipid inside the protein's pores.
  OpenMM's `addMembrane` removes only the lipids that overlap the protein
  shrunk to half its width, then grows it back by position. A porin's
  barrels shrunk about the trimer's axis left lipids where the pores would
  be, and the walls cut through them: 2POR's packings ran away to NaN on
  most nights (4 of 5 attempts here), each time on a lipid that had started
  in a pore, and the one that packed held lipids in its pores. The pores
  are now mapped (slices 0.6 nm thick laid twice half a slice apart, 0.2 nm
  disks on a 0.1 nm grid, enclosed holes of 1.5 nm2 or more; a space the
  subunits enclose, as 2POR's trimer centre, counts), the lipids OpenMM
  would leave with a heavy atom in one are removed from its patch, with
  enough from the other leaflet to make the leaflets equal, farthest from
  the protein and at least 3 nm apart. Once the bilayer is packed, water is
  added only to the pore regions a removed lipid was in, and only where at
  least 20% of the side-chain atoms lining them are N or O: a porin's
  lumen, not bacteriorhodopsin's central cavity, which natively holds
  lipids. No ions are added, so the salt is diluted by 0.9% for 2POR.
  Before the patch is used, OpenMM's own `addMembrane` is run on it and on
  the lipid's name as far as its relaxation, with no force field (about
  13 s for 2POR), and must place the same box and water and the patch's
  lipids where its own tiling does; where it does not, or where it no
  longer makes its context by the name the check replaces, or takes over
  120 s, or where the leaflets cannot be made equal, the bilayer is packed
  from OpenMM's patch as before, the log says why, the manifest records
  `pore_lipids_left_in`, and the methods say those lipids were left there.
  2POR packed on the first attempt with packing seeds (`packing_seed`)
  1863626584 and 975501023: 31 and 32 pore lipids and 11 and 14 more
  removed, 725 and 726 waters added, 309,528 and 309,248 atoms, 400 and 398
  POPC. The manifest records `pore_lipids_removed`,
  `pore_balancing_lipids_removed`, `pore_waters_added` and
  `pore_regions_left_dry`, and the methods say so where any were removed.
  Results change: a protein with lipids in its pores, a porin such as 2OMF
  too, is now built with fewer lipids and with water in its pores. A
  protein with no lipid in a pore builds exactly as before: with POPC, none
  of KcsA, rhodopsin, the beta2 receptor, 6B73, OmpA, bacteriorhodopsin's
  trimer, aquaporin-1, MscL, alpha-hemolysin, a c15 ring or GLIC loses a
  lipid. With other lipids, aquaporin-1 loses 8 (DLPC) or 1 (DPPC), MscL 1
  (POPE, DLPE, DOPC, DPPC), whose pores take water, and bacteriorhodopsin's
  trimer 1 (POPE), whose cavity is left dry. A docs search for "membrane
  lipids" finds the section on choosing the lipid.

- Tests: the test of 500 frames under `ulimit -v` 600000 allows Python's
  small-object allocator and glibc's heap what they take of their own.
  Python's maps its arenas 1 MiB at a time and gives one back once it is
  empty, so a process holds an arena more or one fewer as it starts (2
  or 3, by the hash seed and the environment's size) and at clustering's
  check, from a few KiB of difference: on CI's ubuntu 3.11 leg the run
  read 61.41 MiB of room for 62.43, 1.02 MiB more taken than its reading
  said, with the clustering whole. glibc's heap moves the same way by a
  few pages, 0.20 MiB at most here. The reading and the run each write
  what the two hold, with their mappings and threads, just after their
  `VmSize` at the start and at the check, and the room is asserted past
  them, within 0.25 MiB (it was 1 MiB, the arenas in it). Past both, 520
  runs here took -0.01 to +0.02 MiB more than their reading on Python
  3.10, 3.11 and 3.13, 340 of them under CPU load, where they had taken
  -1.07 to +1.11 MiB more. More than two arenas either way fails, and so
  does the heap moved by more than 0.375 MiB, each with its own message,
  and so does a dump of the allocators the test cannot read, saying
  which. A failure names the threads and the mappings that moved: a thread
  started before the check reads "at the check 6, the reading's 1 and
  5" and "anonymous rw-p +8,208 KiB". 0.5 MiB mapped before the check
  still fails, and so do 3 MiB of Python objects there, 1 MiB more of
  heap, a plan 4 MiB larger, the check skipped and a figure not plotted.

- Docs: the counts, flags and settings say what the code has: 31 analyses
  (28 of the system and 3 readers of a biased run), 364 of the 381 analysis
  options shown in the GUI and its 131 settings, each count held by a test,
  `--sweep`, `--analyze-options`, `--report-region-highlights`,
  `--report-comparison` and the YAML block flags, `--config` the same on
  every command, `include_phase`, the builder's systems, sweeps and button
  names, `fastmdx gui`'s logo and memory flags, `setup.temperature_K` unset
  as the run's temperature, and the API's signatures and `__all__`.
- Docs: behaviour and science as the code has it: no direction claimed for
  a barrier (the curve sits high), `run_corpus(DEFECTS, CLEAN)`, the steered
  `from` computed from the structure and again at production when left out
  (no rate in `steered_work.json` then), but given for a pull beside
  `umbrella` (found with `pair_distance` on the prepared system) or the pull
  run as its own study and named with `seed_from`, the interaction
  thresholds as the rule functions' parameters, histidine's charge from
  setup, the contact error from the statistical inefficiency, a study of
  several runs shared whole, a POST with no `Origin` answered and one
  marked same-site refused, `Q_line` for a drift off a line, Python 3.10 to
  3.13 for a cluster's wheels with `markdown` and `threadpoolctl`, and the
  cost estimate's arithmetic.
- Docs: no em or en dashes on any page (a console line quoted as it is
  printed, the work report described by its fields), and "saved",
  "computed" and "decided" where they are meant.
- The record's `summary.barrier_zero` claims no direction for a barrier,
  `Shortfall` says a length under 1 ns in ps and none in powers of ten, the
  share refusal's summary no longer says a study of several runs is refused
  and names a prepared system changed since and another study's share
  record, `gui --help` gives the logo's limit in KiB, the Ctrl-C line says
  a broken pool's killed run has ended already, and the Agent's stop card
  says what it wrote is saved.
- Tests: a resume starting as the GUI tries the study's lock is checked
  with the probe holding it until the resume has found it taken once, and
  saying so before it lets go. The resume tries again once the probe has
  let go, and is checked to hold the lock. The probe let go before saying
  so, and a resume that took the lock in between failed the test (macOS
  3.11 on CI).
- The Viewer shows the frame asked for while the frames arrive in pieces.
  A piece appended while a frame was on its way showed its frame again
  over it, at the frame shown before: a seek then was undone, and the
  load's own first frame was refused, so the load said the frames could
  not be played (CI's browser leg waited 120 s for frames that had
  arrived). Each piece now waits for the frame asked for and shows that
  one, and the pieces of a load that failed or was loaded again are no
  longer appended.
- Tests: each page's place is read once a poll has applied the app state
  and the status, which it is made from. Read 1.2 s after the page's
  scripts alone, a loaded runner found it empty (6 of 10 under load here,
  none of 20 now).
- Tests: in the test that a broken pool's other workers are ended, the
  idle one has begun before the death. Spawned slowly on a loaded
  macOS runner, it ran no run and took the pool's own SIGTERM before its
  stop listener was on, so it ended before the study looked and nothing
  was said of it.
- With no bootstrap the console says so once, on the `No interval:` line;
  the tail's warning said it again.
- A study's GPU sampler ends with its run on macOS. macOS says EPERM to
  the zero signal for a process group whose members are all zombies, and
  the sampler read it as going, so it did not end with its run; the
  sampler's test failed on CI's macOS legs on it. Linux answers success
  there, and the leader's state was read. EPERM now means nothing is left
  that this user may signal: another user's processes, or, for a group on
  macOS, this user's zombies. `ps`, or `/proc` where `ps` cannot be run,
  says whether one is still alive, for a group and for one process. For
  one process there was no macOS fault, a zombie answering success on both
  systems; another user's zombie is now read as ended, where EPERM was
  taken for alive, and another user's process that `ps` does not list (a
  `/proc` mounted `hidepid=2`) is alive still.
- Where `ps` cannot be run (a container built without procps), a run that
  has ended and is not yet reaped is read as ended from `/proc`. It was
  read as going until its parent reaped it, and its GPU sampler read on.
- Tests: CI's coverage leg runs its browser files on two workers. One at a
  time they took 1 h 56 min after 23 min on every core, against the leg's
  180 minutes.
- Tests: CI's other legs run the tests that drive no browser on every core
  and the browser files one at a time after them, as the coverage leg then
  did.
  On one core two were cancelled at 90 minutes with nothing failed; their
  limit is now 120. On every core, on every leg, a hung test fails once at
  600 s with its stack and the next test runs, where its worker was ended
  and the test run again on each new one. If its cleanup then waits on what
  hung, every thread's stack is written at 660 s and its worker ended. A
  worker that crashes or is ended ends the run on every core, naming its
  test, and the tests not yet run there are not counted.
  The browser test of a rerun over an unfinished round has a file of its
  own, so the other tests of a failed round run on every core.
- A biased run's cluster populations are reweighted at any stride or
  start. Labels not one per frame were left out of the reweighting with no
  word, so a clustering of every k-th frame had no reweighted populations.
  Each frame clustered is now weighted by its own weight, from the frames
  the clustering's record says it read; labels whose frames or weights
  cannot be read are refused by name (`populations_refused`, said in the
  report), never counted unweighted.
- The Viewer's States place each label on the frame it is of. The labels
  of every k-th frame, or of a clustering begun later, were read as the
  first frames analysed: every 3rd of 30 frames put frames 9 to 29 in the
  state of frame 27. The States sentence says the stride.
- Clustering plans on at least 106 MiB of resident memory at any number of
  frames. A few hundred frames were planned on their map alone, 10 to 48
  MiB, where in `fastmdx analyze` they peaked at up to 74.1 MiB from the
  check; under a container leaving 14 to 45 MiB, the stride the refusal
  named was killed. The 31 MiB more that CI's Python 3.10 leg took of a
  whole clustering than this machine is planned on too. With less than
  about 148 MB of room, clustering is now refused at any stride.
- A metadynamics study reads its own record after it is analysed. Its
  `resolved_config.yml` listed the reweighting pass (`reweighted`) under
  `analysis.include`, and `fastmdx report` and `fastmdx analyze --rerun`
  refused the study (exit 2, "No analysis is called 'reweighted'");
  `fastmdx resume` of a study whose analysis did not finish ended with a
  traceback (exit 1). An umbrella-window study's record lists the name
  too: its extension (`explore` with `resume_from` and `extra_ns`, and
  the rounds of a study run until it knows) ended with a `ConfigError`,
  and `fastmdx resume` of an extension stopped before its join exited 1
  with the study's analysis set aside in `previous/`. A study of several
  runs left a run's report as it was where it wrote it again. The record
  lists the analyses alone, and a record saved with the name reads, in
  `report`, `analyze --rerun`, `resume`, an extension and its join, and a
  run's report written again alike; the GUI's Analyze again, and the
  Agent's offer of it, offer the analyses alone, and the reweighting's
  own section offers no Analyze again (it opened with nothing ticked). A
  Config that names `reweighted` in `analysis.include` or `exclude` is
  refused by name, as before: the reweighting runs wherever a bias
  applies.
- The timeline's medoid marks give a cluster's share "of the frames
  clustered". Clustering's sentences say "every frame from frame N" for a
  start alone, the stride as an ordinal, and thousands alike ("All 12,000
  frames", with "4,000 frames").
- Tests: the test of 500 frames under `ulimit -v` 600000 sets the limit
  from what a run of the command line holds at clustering's check, read in
  a run of its own kind, and the reading and the run load bytecode
  compiled into a cache of their own. With the source's bytecode written
  by the reading and loaded by the run, or some of it stale, the run held
  4 to 8 MiB more than the reading said and was refused its own frames
  (Python 3.11 here, 55.0 to 59.6 MiB of room for 61.0). CI's coverage leg
  refused them (56.0 MB of room for 64.0), but its child processes are not
  traced: the earlier form was refused here without coverage too, from a
  fresh tree writing its bytecode (57.7 MB for 64.0), and passed or failed
  under `--cov` as the caches stood. The room the check reads is now the
  one the test means, 62.2 to 62.5 MiB, and 3 MiB less fails.
- Tests: the 600000 test sets its limit in the run's own interpreter, from
  what that interpreter holds as it starts, what the reading took from
  there to the check, and the room 600000 left tri-alanine. The limit was
  set from another interpreter's start, and on CI's ubuntu 3.13 leg the run
  read 56.9 MB of room for 64.0 MB on 2 runs of 5, 8.1 to 8.2 MiB short;
  coverage is not the cause, as pytest-cov 7 traces no child process. A
  run that takes more than the reading between its start and the check
  still fails, and says both: one more thread started where the room is
  read gave 54.38 MiB for 62.43, 8.05 MiB more than the reading. One more
  thread at the interpreter's start passes, and a plan 3 MiB larger
  still fails. The record is removed before the run, and a missing
  reading or record fails with the run's exit status and output.
- Clustering plots each figure once what the figures before it held is
  freed, and so do the projections. A figure saved and closed held its
  canvas until Python's garbage collector next ran: on Python 3.10, four
  were held as the dendrogram was plotted, and under `ulimit -v` 600000
  tri-alanine's 500 frames, planned at 61.0 MiB in 62.4 of room, ran out
  plotting it (`std::bad_alloc`) at 56.3 MiB past the check, on CI's 3.10
  leg and here, from a fresh bytecode cache. The dendrogram's figure was
  also held by a local of the run until the clustering ended. That run
  now peaks 26.5 MiB past the check on 3.10, 15.0 on 3.11 and 32.5 on
  3.13, where it peaked at 56.3, 55.7 and 43.6; the plan is unchanged.
- A figure not plotted for memory is said to need what plotting it maps,
  from its own size: 2.15 canvases of its pixels at 300 dpi and 5 MiB,
  and a mesh at 116 bytes a cell, said as the room to leave for plotting
  it. 40 MB was said for every figure; and as `save_figure` closes the
  figure it runs out saving, its size is now carried on the error, where
  the house figure's room was told otherwise (a timeline of 13 x 8.4
  inches told 21.8 MB needed 86.5). Counted on a run's first figure, the
  k-means timeline, in a new process, with one malloc arena and glibc's
  other malloc settings unset, and again with this machine's thresholds
  fixed, on Python 3.10, 3.11 and 3.13: it needed at most 23.5 MiB at the
  house's size, 46.95 at 10 x 6 inches, 82.48 at 13 x 8.4 and 176.79 at
  20 x 12, said as 25.15, 49.29, 85.61 and 182.15. Two canvases and 6
  MiB, counted on a figure that had run out once in the same process,
  told 80.98 at 13 x 8.4 and 170.79 at 20 x 12. The map of 2,000 frames,
  1,000 cells across, needed 130.0 MiB and is said as 135.5 (at 112 bytes
  a cell, 127.3). The landscape of the projections counts its mesh. The
  map's data past 1,000 frames, not saved, is no longer told "Its canvas
  is the same at any stride" with no number.
- Clustering plans its map of 1,000 cells at 169.2 MiB, up from 162.5:
  CI's Python 3.10 leg measured a whole DBSCAN run with a wide `eps` at
  169.1 MiB at 2,000 frames. On another machine, 18 runs on 3.10, 3.11 and
  3.13 peaked at 138.1 to 149.0, each at the map, with 7.9 to 8.1 MiB
  held as it began: nothing of DBSCAN's. The whole-run test now says what was held as
  the map began and the peak before it, and the tests that count memory
  run their processes with glibc's default malloc, not settings taken
  from the environment.
- Every page of the docs names the interface the GUI. Four lines said "the
  browser": where the Agent's attempts are capped, where its API key is
  typed, the one server for `fastmdx gui` and `fastmdx agent`, and the
  command that watches a run. The test that held three pages to it now
  reads every page in `docs/` and the README.

- The docs search reads a setting named in code in a table row's first cell
  as a name, so "what does ligand pose do" finds the `ligand_pose` row
  whatever the other pages hold (it fell to fifth when the drift page
  grew).

- A study whose stopping rule's round failed while it extended its runs (a
  worker killed for memory: `BrokenProcessPool`) printed "Batch complete: 3
  ok, 0 error(s)" after "Stopped: extending ... failed", exited 0, and was
  read completed by the GUI and the Agent, from its runs, each of which had
  ended well. One reading of `stopping.json` (`stopping.round_ended`) now
  says it failed (or stopped, where asked) in the CLI's summary ("Batch
  failed", the round's sentence and the `fastmdx resume` command with what it
  would run, last) and exit code, `batch_manifest.json` (`round_ended`), the
  GUI's status, sidebar, All studies and Overview (its card too, with the
  runs' range of production), the Agent's records answers and context, and
  the comparison report, which leads with it and says it once; the runs the
  round extended are named, and the others said by their production, their
  extension not finished (never "not extended": a killed worker may have run
  part of it). A round stopped when asked exits 130; a failed run is said
  before it. The same for a study of one run (its status, records answer and
  report page) and for one analysed again with `--rerun`, which said "Batch
  complete" and dropped `round_ended`; a study whose process was killed hard
  mid round, its record left "running", is said interrupted, not completed.
  A resume whose round fails again is not done, and a study of one run is
  judged again by `fastmdx resume`, which said it had nothing to carry on. A
  study whose rounds ended well is said as before.
- `fastmdx resume` after a partial round (one run extended, another not)
  extended every run from the shortest, so the runs extended went past the
  ceiling (36 ps of 30 ps). The runs not at the round's length are now
  brought up to it first, as the round's sentence says, and then judged.
- While a study's rule extended its runs, its `batch_manifest.json` listed
  only the plan, so each extension built the comparison across its runs from
  none ("Comparison report needs ≥2 successful runs (found 0)"): the runs
  that finished are written before the rounds.
- A study of one run whose process was killed mid round was carried on by
  `fastmdx resume` without its rule: its extension was finished, its record
  left "running", and it then read completed. The resume now carries the
  run's extension on to the round's length and judges it there, as the
  round's sentence says, and holds the study's process record while it runs,
  so the study reads running (All studies, the sidebar and the Agent said it
  was interrupted, and to resume it), and a resume killed in turn reads
  interrupted. A run not carried on leaves the round said failed, never
  "running". Its status page says the round's sentence, not "The run ended
  without recording why."
- After an extension that failed with an answer of its own (its checkpoint
  refused inside the piece), `fastmdx resume` gave that answer again, wrote
  "Not applied" over the round's failure and printed "Batch complete", while
  the round's sentence said it would extend the run. The sentence is now
  read from what the resume does: it does not carry the round on, and names
  the piece to move out first. The round is still said failed after it, and a
  study with a run in error is not said "Batch complete".
- A worker killed while the runs were extended side by side was blamed on
  the first run, since every run of a broken pool gets the error: no run is
  named now, and a run that reached the round's length is said extended, by
  its production. A stop asked while an extension was past its production
  (its analyses or report) was said failed, exit 1: it is said stopped, exit
  130, and `fastmdx resume` of a round stopped when asked exits 130 and says
  its sentence once.
- A ceiling lowered below the longest run before a resume: the shorter runs
  were brought up and judged beside it, past the ceiling. The runs are not
  judged together now, and the round and the sentence say so, with the
  ceiling that would judge them. The GUI shows the `fastmdx resume` command
  as plain text, without its code marks.
- A resume after a failed round, in a study with a run that failed before
  its rule, said the round was not carried on for that run and carried
  nothing on, at every resume: only the runs the round judged count now.
- A round whose extension failed in its analyses (an error, not a piece's
  answer) said `fastmdx resume` judges the run again, while the resume
  refused it as an answer and advised `fastmdx resume` again. The sentence
  is read from what the resume finds, and says to analyse the run again
  (`fastmdx explore --output RUN --include analysis report --rerun`) before
  resuming. Where a resume does not carry a round on, its last line is the
  round's sentence, not an extension outside the rule in ns. A study of one
  run is named "the run" in its round's sentence, not by its folder.
- How a failed round's study stands was read, for every page, from its
  pieces' records where the study's links led out of it: read now as every
  other record of the study is, held to it.
- A ceiling lowered below a run, where another run's extension was cut: the
  cut piece was carried on past it. No run is carried on now. A round cut
  while it brought one run up names that run; runs whose extension was cut,
  or whose joined pieces' analyses are owed, are said carried on first, and
  a study of one run cut after its join says its round on its status page.
- A piece stopped when asked at its last step (a Ctrl-C in its last frame
  interval) wrote its checkpoint at its full length, said not finished, and
  every join refused it ("Segments [2] did not finish"): such a study could
  never be resumed, while every page said `fastmdx resume` carried its round
  on, and the resume said "Batch stopped", exit 130, with no stop asked. The
  join now takes a piece whose checkpoint is at its last production step as
  finished, the sentence says the resume joins it first, and a resume a run
  refused is not counted stopped.
- A run whose extension failed in its analyses was counted ok ("2 ok, 0
  error(s)", the manifest, the Agent) until a resume refused it: it is
  counted in error from its own record, before a resume as after.
- A study of one run stopped between its round's piece and its join, its
  record left "running" with no process record, read as owing only its
  analyses, and the Agent gave the means of before the join as the run's: a
  round left running with no process holding it is read cut, with what the
  resume runs, and the Agent says its means are of the pieces before the
  join.
- A ceiling lowered below the length cut extensions run to: the resume
  carries no run on, as it does below a run. Nothing then is recorded as a
  round, the round's failure is still said, the CLI says each run as it
  stands and "Batch stopped" with the round's sentence last, and a study of
  runs leaves out its runs' own remedies above that sentence. An error in a
  run's analyses is not said to give the same one again.
- A piece stopped at its last step was joined as finished, while its own
  records still said it stopped: after a resume that ended its study at the
  ceiling, All studies, the Overview, the Agent and the run's health said
  stopped for good. The runner now says a run stopped at or past its planned
  end finished (its checkpoint's record, and production completed in its live
  record), and records written before are read by one function
  (`joining.piece_finished`) with the runner's own planned steps, for the
  join and every page. A variable-step piece is read by its planned steps
  too (its clock is not its plan), so such a study is carried on as well. A
  resume a run refused is said refused ("Resume refused"), exit 1, not
  stopped.
- The Agent's note on a run whose means are of less than its production says
  the span its means are of, says the pieces are being analysed while a
  resume runs, names analysing again where its analyses ended in an error
  (its "What would fix it" too), and says a last piece not joined. A study's
  manifest counts a run stopped or cut in its rounds as the summary and the
  Agent do, the summary says a cut run cut, `round_ended` no longer saves a
  sentence that a raised ceiling makes stale, a resume at its ceiling adds no
  round again, and runs stopped side by side are each named.
- A Ctrl-C in a round of several runs exited 1 once its runs stopped in the
  round were recorded in error: the exit code is read from the study's state
  (130 for a round stopped when asked, 1 for a run's own error or a refused
  resume). A study of one run stopped at the last step of its production, not
  split into pieces, was resumed by its analyses alone, its rule never applied,
  and read stopped for good: its resume applies the rule its record says it
  applies, and a run whose production is whole reads completed once its
  analyses have run. A rule changed since a study's last round is judged, not
  skipped as "Nothing run"; a resume that ran nothing says so last.
- A run whose round piece reached its end read completed before its pieces
  were joined: it reads stopped, its join owed, until the join takes the
  piece in. The runner's stop at the end writes the run's own step and its
  frames, and a piece's frames are counted from its checkpoint unless it
  finished cleanly, so the whole run's counts no longer fall back to its
  first piece. A run whose analyses ended in an error says failed on its own
  page, with `fastmdx explore --output RUN --include analysis report --rerun`,
  as its round, the CLI and the Agent do. The Agent's span of the means
  follows the analysis's stride, its run's length is said one way, it says a
  next piece is being simulated (not joined) while that runs, and a study
  being carried on never reads completed meanwhile. A refused run is counted
  once among the errors.
- A study of pieces whose piece config does not read was said to have run
  its first piece's plan: the plan's length is taken only for a run not split
  into pieces. A run stopped at its last step and resumed still recorded its
  simulation stopped, so its fixes, the Agent's remedies, its page and the
  timeline offered `fastmdx resume`, which did nothing: the resume now records
  the simulation whole once what came after it has run (the stop saved beside
  it), and a study asking no analysis reads completed by the phases it asks.
  Runs stopped or cut in a round are recorded as such and left to the round's
  sentence, not offered as a refusal with no code costing nothing. A resume's
  last line says what it did (its analyses, its rule applied, nothing
  simulated); a catch-up stopped before any run moved is not a second round;
  a run whose extension never began is said so; a refused resume's card says
  Failed as its header does; the Agent says a piece stopped at its end is
  being joined; the stop at the end writes its simulated time; and the
  header's state is not cut at 390 px.
- A resume of a run stopped at its last step said the run whole before its
  rule was applied: ended there, it read completed with its rule never
  applied and no fix offered, and ended between the Manifest and the live
  record, it read stopped for good. What a resume says it finished is now
  written last, after its analyses, its rule and its live record, and a run
  whose stop is not yet said whole reads stopped, with `fastmdx resume`,
  which finishes it. The rewritten phase lists the files the run wrote, and
  its record its frames and length; its Problems no longer list the stop.
  A resume stopped as it carries its round on keeps the round said stopped,
  counts its runs as they stand and exits 130; a Ctrl+C in a round outside
  production (a join, a catch-up's start) is a stop asked, never a cut, a
  traceback or lost. A piece run to its end and never joined reads stopped
  with its join owed, its frames said of what is joined. A catch-up is folded
  only into a round stopped when asked, with what it began; each extension
  is recorded as it begins; every reader numbers rounds as judged; a batch
  resume ends with its rule's outcome; the run page's Project status is the
  study's state; and at 390 px the account button stays on the header's row.
- The run page's two status rows are one reading, the study's state; a run
  waiting for its study's next round says waiting on both. A study whose
  rule was never applied to runs that ended well (killed before its first
  round, or stopped before it was applied again) reads interrupted or
  stopped with `fastmdx resume`, not completed; a run joined and not
  analysed is not counted completed. A piece run to its end and never
  joined says why in its own words (cut, or stopped when asked), whether
  or not its config sits beside it, and a study killed holding its lock no
  longer reads "Not read". A production begun after a stop in the rounds
  ends at its first frame; a stop while the rule judges names no run; the
  GUI's own stop in a round says the round ends; a resume that finished a
  run's records says so; and a Ctrl+C after its last write is not a stop.
- Every reader of a study's state takes it from one derivation
  (`round_ended`, then `study_state`), listed in docs/production.md and
  walked over each state by a test: a piece killed before its join reads
  interrupted on the header and health (it read Failed), with its own fix
  (not "Nothing has been written for a day"); a study whose rule was never
  applied says so on its health, its rule's card and to the Agent; a
  production begun after a stop in the rounds takes no step, and a plain
  run's stop keeps its grace period; the study's lock is opened without
  blocking (a FIFO there hung the study list); a piece run by a resume that
  was killed is not said stopped when asked.
- The Agent's health line and the AI app's record, its run-ended note,
  `fastmdx share`, the Report page and the long-enough answer read a study's
  state from the one derivation too: a rule never applied is not "Completed"
  there, nor shared as finished, and the Report page says a round's ending.
  A run's page in a study of several reads of its study only its record of
  its rounds ("Not read: ../../resolved_config.yml" is gone). A resume notes
  in that record that it carries the study on, so one that died reads cut,
  never stopped when asked, whatever its files' times; a link at the lock's
  name is no lock and is not opened. The no-step stop and the fixes of a
  run of a study of several give the study's `fastmdx resume`; "saved", not
  "kept", for what is stored.
- `fastmdx share` of a study of several runs refuses one whose round failed,
  was stopped or was cut, or whose rule was never applied, with the round's
  sentence and the study's `fastmdx resume`, before it reads each run. The
  rule's card on a run's page takes the ceiling from the record of rounds,
  and reads nothing of its study it is not given. A round that failed in its
  join is said failed by the fixes card, the run's page and the Agent's
  record, never cut. A resume's note in the record names its process as the
  study's lock does, so another process given its number since is not taken
  for it. The rule's card of a rule never applied says its measure was not
  judged; the run-ended note gives the round's sentence once; the Report page
  of a study of one run says its round above its report.
- A run's page shows its study's rule card, read as the study's page reads
  it, so what it says a resume does follows the ceiling the study's config
  now sets. A study killed and then found after the machine restarted reads
  cut, not completed, and is not shared; one whose run record is another
  machine's reads running. A run whose join failed is headed "Stopped with an
  error", its status bar "Joining failed"; a failed round whose resume died
  reads cut. `fastmdx share` names the phases that did not finish where no
  round says; the Report page says a round once, and a copied study's saved
  comparison says the folder it was written in.
- A study saved in a folder named `runs` has its own rule card again; only a
  run its study names reads its study's. A study whose process record was
  written on another machine or container reads as its records say it ended,
  saying where the record was written, not running on one page and completed
  on another. A study read where it was written (a relative output, a linked
  folder) is not said copied. The rule's card gives one ceiling, the one a
  resume uses, and names a linked-out config as not read. A failed join's fix
  has its own code, `simulation.round.join_failed`, and is counted at its
  production's end.
- A study going on another machine or container (its process record
  another's, its records written within a day) reads going, saying where,
  never interrupted with a resume offered from here; once quiet it reads as
  its records say it ended, its fix the person's to run once it has ended
  there. A study is going while any of its runs' locks is held, and
  `fastmdx resume` refuses before writing anything while the study's or any
  run's lock is held (it rewrote a finished run's report first). Problems
  are read on a run's page and on a study under `runs/` again; a run whose
  study's record of runs is missing or broken is still that study's. A
  failed join's code is SEMANTIC and its fix, to put right what failed it
  first, is not run from the GUI at once.
- `fastmdx resume --taken-over` carries on a study whose process was
  recorded on another machine or container once you know it has ended
  there; the GUI never runs it. Without it, such a study reads going while
  its records were written within the last hour (their own timestamps, so a
  copy reads the same), saying when it can be resumed from here, and then as
  its records say it ended. Every reader of a study going there agrees (its
  run pages, the rule's card, the run-ended note, the Agent); a finished
  run's joined pieces' records are not read as going; a resume refused on
  this machine, or an extension of a run of a study held elsewhere, writes
  nothing first. Problems are read on a run page whose join failed or was
  cut; a one-run study whose resume died as it judged its rule owes the
  rule; a round cut in its join gives its resume on the Fixes card; one
  reading of "a run of a study" everywhere.
- A study's process stamps its own process record every 5 minutes in every
  phase (a heartbeat), and the hour of quiet for another machine's study is
  counted from it: a study in a long setup, analysis or join there no longer
  reads quiet, nor is it resumed from here. An extension of a one-run study
  running here or going elsewhere is refused before anything is written, a
  piece set aside is not read as going, the runs of a study going elsewhere
  read going, an hour's quiet is said as an hour, the time left names its
  zone and quotes the folder, and `--taken-over` refuses a lock held now,
  naming it.
- A process record is written beside itself and put in place whole, the
  heartbeat's stamps too, so a reader never finds it empty or cut short and
  a kill or a full disk mid-write leaves it as it was; it is removed at exit
  under the holds' lock. A run's page of a study going on another machine,
  read as the GUI holds it, reads going, and the Agent's records answers
  say a study is still going and offer no extension it would refuse.
- Analyze again, Write it again and `fastmdx report --rerun` refuse a study
  running or held on this machine or going on another machine before
  writing anything, as a resume does. `fastmdx report --rerun` of a study whose
  round was cut says the round and its resume, not "Batch complete". A
  process record's temporary is made new beside it, a leftover of a killed
  stamp is removed by the next write and not fetched back from a remote
  machine, and the heartbeat outlives a full disk. The Agent's going line
  says where once.
- `fastmdx report/analyze --rerun` of a study running, or held by a resume,
  on this machine, or of one of its runs, is refused before anything is
  written ("is still running"), for a study of several runs too. Process
  records are written with the umask's mode, as files written in place
  are, so the group reads them. A rerun of a study whose resume died says
  its round as every page does. Analyze again and Write it again of a study
  whose round is unfinished say it was done where no run of it ended in
  error, then the round's sentence and what carries it on. A refusal for
  another machine says the rerun can be asked after the time it names, its
  command set as code.
- A rerun over an unfinished round that failed is said failed: the GUI says
  the error with its run and reason, then the round; the CLI counts such a
  run an error and says what would fix it. After a clean rerun the GUI's
  state is completed. A study's own records answer says it is going on
  another machine, as a run's does, and the refusal for a run of a study
  going here names the study.
- A rerun's exit code says what it did, whatever round its study was left
  in: 0 where each phase it ran ended well, 1 where one failed, 130 where
  it was stopped (a run it stopped is counted stopped). The round is still
  said after the tally, read again at the end where a run failed. The GUI
  reads the rerun as done by its exit code alone, and words a failure from
  the phases it recorded (on a run's own page, and of a study of one, too)
  or else from the log, with the command that carries the round on set as
  code; a rerun stopped by Ctrl+C reads stopped. Write it again's question
  says the report is saved in previous/.
- A study whose worker was killed (out of memory, a kill) never ended on
  Python 3.12 and later: the broken pool sends its other workers SIGTERM
  alone and waits on them, and a worker takes SIGTERM as a request to stop,
  so one waiting for work waited for ever. Each is now ended once it holds
  no run: at once where it carried none, once its run is saved where one
  was stopping, at most after the stop grace and 10 s. A stop asked
  meanwhile (to the study's process alone, or a Ctrl-C at the terminal, now
  taken after a SIGTERM as the stop under way) is waited out the same way;
  a second one ends the workers with the study, saying so, and none is
  left behind. On 3.11 and earlier the pool ends its workers itself; there
  the study only wakes it and ends them at a second stop. The study sees a
  worker end from threads of its own (the pool's may see it only at the
  next result, and in a round's extensions nothing else woke it, so a stop
  did not reach the other runs) and gives the pool no more runs: the ones
  queued are said not started (3.12 and later waited for ever handing it
  the next; 3.11 raised `BrokenProcessPool` out of the study). A run's hold
  writes over a record its ended process left. A worker's stop listener
  imports nothing, so two quick stops no longer end an idle worker.
  Another container on the same host is told apart only on Linux, as the
  docs now say.
- A stop in a parallel round of the stopping rule's extensions, "stop now"
  too, let the extensions still waiting begin and run to their end: they
  are now handed out as workers free, and none begins after a stop. The
  GUI's Stop counts as a first stop, so one Ctrl-C after it lets a run save
  at its frame; a first Ctrl-C after any stop says the stop is under way
  and how to stop now, and a second stop says it is stopping now. A
  checkpoint, its sidecar and its seal are written as one set: a kill as
  they were written left the checkpoint at the new step, its sidecar at
  the old one and an empty seal, which nothing could resume.
- A study stopped by SIGTERM or the GUI's Stop exited 1, and one stopped by
  Ctrl-C 130: every stop asked now exits 130, unless a run ended in an error
  of its own. A second stop (stop now) records the round stopped when asked
  and writes the batch manifest before the study ends, where its record was
  left "running" and the GUI read it interrupted; its line names the study
  to resume, not the run. A broken pool's runs are read from their own
  records: one saved where it can be carried on is stopped, the killed
  worker's own ended with it, each with `fastmdx resume`, where both read
  "error BrokenProcessPool" with nothing to fix it. Runs that never started
  read "not started" in the GUI, not "waiting", and are priced at their
  study's plan, not the package's defaults. `fastmdx explore --dashboard`
  says the study stopped or ended with an error, not "complete". A pack
  carries a checkpoint's waiting files only with the checkpoint.
- An integrator refused for having no thermostat was told the permitted
  ones without brownian, which is permitted with the friction it needs.
- A stop now is its own exception, carrying the signal that asked it: a
  second SIGTERM is recorded as SIGTERM, where the run's record said
  "stopped by Ctrl+C" with `signal: SIGINT`, and a KeyboardInterrupt no
  listener heard keeps its meaning. A study listens for a stop for the whole
  of it, its first pieces to its summary: a second stop to a parallel study
  in production says each run going stopped (its live record too) and the
  others not started, and prints the summary, where it left its records
  "running", its runs interrupted and waiting, with no fix; one while its
  runs are judged records the round stopped when asked; one while its
  comparison is built exits 130, where the signal ended it (143). The rule's
  record and the batch manifest are written whole or not at all. "Stopping
  now" names a study of one in a folder named `runs` by its records,
  not the folder above. A study whose worker was killed reads "Batch
  failed" and failed in the GUI, and `fastmdx resume` of it exits 1 as
  `fastmdx explore` does, not 130; its saved survivor says it saved, and
  the fix says each run's stop, not "a refusal that has not been given a
  code yet".
- A third stop as a parallel study's workers end after a stop now is the
  stop under way, and says nothing: it was taken as another, and every run,
  those in production too, was recorded not started. A run begun is read
  from its own records. The count of stops is the study's: a run's report
  written again after the rule's last round forgot the first, and the second
  SIGTERM was dropped, the study ending "Batch complete", exit 0. A Ctrl-C
  then a SIGTERM are recorded as the two. A killed worker with no stop asked
  has its rule's record say the worker ended and the rule was not applied,
  not "Stopped when asked". A first stop after every run has ended, or during
  the preparation the windows share, says what the study does then. The
  price of carrying a study on whose rule has rounds to come is a floor, with
  the ceiling its rule may extend the runs to.
- A second stop in the report phase of a run's report written again, after
  the rule's last round, stops the study: its phase took the stop now, and
  the study said "Stopping now", then ended "Batch complete", exit 0, the
  report removed and never written. It exits 130, the run said stopped with
  its report not written, its manifest's report phase said stopped, and
  `fastmdx resume` named to write it. A stop while a stop now ends the
  study is that one and says nothing, the study listening until it ends:
  outside a parallel study's pool a third was another stop now, said twice,
  that cut the study's summary, and a fourth SIGTERM ended the process
  (143). Where a run's phase, or a round's extension in the study's own
  process, took the stop now and the study goes on to finish, the study says
  so, and a further stop ends it at once, exit 130. A first stop once the
  rule has decided (not a round that failed), or its last round is judged,
  says the study finishes. A resume whose worker is killed leaves a cut round
  said as it ended, and otherwise says the rule was not applied "again";
  after a round stopped when asked it exits 1, as `fastmdx explore` does, not
  130, where the killed worker's run is recorded ended with its worker. A cut
  report's config is put back whole, with no temporary left beside it. A
  resume priced at nothing with its rule's rounds to come says "Costs only
  what its stopping rule's rounds run.", not "Costs no simulation". A stop
  now in a resume is named by both its stops. Workers a stop now ended are
  not said ended abruptly. `docs/production.md` says the mixed stop now.
- After `fastmdx explore` (or `xplore`) or `fastmdx resume` has stopped its
  study, a stop as its summary is said, or once the command's work is done
  and it ends, is the stop under way and is ignored: one after "Manifest:"
  ended the process by the signal (143, or Ctrl-C's), and one as the summary
  was said printed it twice. In the work after that study (a resume reading
  its runs' records, a resume's join) a further Ctrl-C or SIGTERM ends the
  command, "stopped when asked", 130, where a SIGTERM ended it by the
  signal. Between the studies of an `explore` that carries a study on
  (`simulation.resume_from`) a Ctrl-C says "stopped when asked", 130, as
  `resume` does, not a traceback. The GUI that `explore
  --dashboard` leaves running still ends on Ctrl-C. A study of one says it
  finishes once a stop now was taken, not that it writes a comparison. A run
  its round stopped is read so in the batch manifest of a study stopped now,
  once its live record says so, not "ok, nothing to carry on" or cut.
- A further stop once a study heard one now says "stopped when asked" once:
  `explore` said nothing, and a resume whose study's summary already said
  what carries it on said it again. In a resume of a study of one it is
  named by its signal, not "(Ctrl+C)" for a SIGTERM. A SIGTERM as such a
  study stops listening no longer ends the process by the signal.
- A study with `budget_hours` stopped in setup's study (a Ctrl-C, a SIGTERM,
  the GUI's Stop, or a stop heard as that study ended) no longer goes on to
  its price and simulation, nor is refused for want of a particle count: it
  exits 130, "stopped when asked", and from `fastmdx explore` names the
  command as it was given, with `--force-overwrite` added, as what runs it
  again, its setup first. From `fastmdx agent --autonomous` or Python it names
  no command, and says the study is run again from its setup. A Ctrl-C or a
  SIGTERM in its pricing (the GUI's Stop there too), or any stop there once a
  study heard one, does the same, not a traceback or a process ended by the
  signal. Where the line names no `--output`, the command names the study's
  folder with `--output`, so it runs again there, not in a new folder named
  for the time, whether the config's `output` named the folder or nothing
  did.
  `fastmdx resume` runs setup alone for such a study and reads it finished, so
  its stop lines, its runs' records of the stop, a run it did not start, its
  fixes (without a price) and the GUI's Stop say what runs it again instead.
  The study saves that command, and the folder it was typed in, in its own
  record (its batch manifest, or a study of one's Manifest), so a stop heard
  as a run's setup ended, which no run's record says, is read so too. Its
  fixes' records (`/api/fixes`, `fastmdx resume --json`) carry that folder
  (`cwd`), and its lines, the GUI's card and the terminal text where the GUI
  does not run it say it ("Run, in <folder>: ...", `cd <folder> && ...`).
  Where that folder is gone, or the study was moved or renamed since it
  stopped so that the command's `--output` (read as the command run reads
  it: `~` after `--output=` not expanded; a command saved by an earlier
  build with no `--output` is read by its config's `output`, and refused
  where that names none either) is not the study open, the fix is not runnable and nothing is run into the old path. It
  says why first (`refused`, its code marks set as code on the card), and
  what to do instead, and gives the command only as it was typed ("It was
  typed, in <folder>, as: ..."), never as the thing to run; `POST /api/fix`
  of it answers with the refusal alone, a link out of the study or not.
  The fix's command leaves out explore's dashboard flags (`--dashboard`,
  `--dashboard-port` and the rest, and their prefixes), since the page that
  runs it watches it. Where the line had `--dashboard`, its study is in the
  folder explore made of `--output` with `~` expanded, so the fix names
  that folder in full. The stop line and the final line say the command as
  it was typed. A study with a budget still starts no GUI for `--dashboard`.
  `fastmdx agent --autonomous` says a study stopped or failed
  in its simulation so, exiting 130 or 1, not "Ran within the budget." and 0.
  `--force-overwrite` and `--rerun` now reach both of its stages where only
  setup is there; over a study holding more they are refused before anything
  is changed, naming what would go, since setup runs again before the price is
  known. A run the second stage did not reach, the study stopped in an earlier
  run, is now carried on by `fastmdx resume`, where it was read finished with
  its setup alone. Its study stopped when asked in its simulation exits 130,
  and one with a run that failed exits 1, as without a budget, where both
  exited 0.
- A run's `resolved_config.yml` is written whole, to a file beside it that
  is then put in its place, by the run and where a study's phases are put
  back after some were run again: a stop raised as it was written left it
  cut short, and the study unread.
- A stop's lines (the first stop, the stop under way, stopping now) are
  said once, by the study's process: each worker of a parallel study said
  them too. A study of several runs one after another says them on the
  terminal as well as in the run's log, where they went alone, so a person
  saw nothing and pressed again. A part-moved checkpoint set is finished
  before the next write and once a resume has loaded it.
- A run whose means are determined and carry the image note, the solute
  within the cutoff of its image in some frames but not in contact in every
  one, was told "By its records, yes." and "Then replicas." in the Agent's
  answers, and its Overview led "All 3 means are determined.", with no word
  of the note. How many of its means may be biased is said once, with what
  lifts it (`image_note.noted_said`), replicas are advised in a larger box,
  and "yes" is not said alone before a note.
- The advice of a larger box names its setting (`setup.solvent_padding_nm`)
  and how large is enough: the solute kept farther from its image than the
  run's cutoff, with its value.
- A run of one mean in contact with its image in every frame is said "Its
  mean", not "Its means", in the Agent's answers.
- Compare, for two studies differing in several settings, says a resolved
  difference beside a noted mean may be that bias "and not the settings
  that differ", not "the setting".
- The line said of a study's record written with both `include` and
  `exclude` is said in the study's own log (`utils.logging.log_in_the_study_s_log`):
  it was logged as the record was read, before that log was attached.
- A record's line about its `include` and `exclude` is written in the log
  of the study it is about, in the folder the study is in now, or in each
  of its runs' logs for a study of runs, and in no other study's log; on
  the console alone where the study is not known. It went into whichever
  study's log was attached then or next, and a copied study's line, held
  for its old folder, into none. A held line is dropped once another
  study's log is attached.
- The Agent's answers count a run's means as the Overview does
  (`overview_view.means_counted`), the production's thermodynamic means
  counted apart: they said "All 4 observables assessed had equilibrated,
  and each mean is determined" of a run whose Overview counted one mean,
  then asked for more production for its total energy. The yes counts the
  means noted ("though 1 of them may be biased"), a run of one mean is
  "Its mean is determined", and they say a note is beside each mean on the
  Overview, not "as said beside it", where none is beside them.
- The records text the Agent reads puts a mean's image note after its
  verdict, as the chip under an answer does.
- The report's Methods give an extended study's production under 1 ns in
  ps ("to 300 ps of production in all"), not "0.3 ns".
- The Agent's looks validation reasons the 1AKE box width's tolerance from
  the 2.0 nm default padding: 5% of 7.9 nm is 0.39 nm, and a width at the
  1.0 nm padding before it (6.9 nm) is told apart.
- The report's Convergence table reads each mean, its error, its frames
  discarded and its independent samples from the analyses' records as
  written, and says which it works out from the series where no record holds
  them. It worked each mean out again and rounded it twice, so SASA's
  recorded 4.7592 read 4.7591.
- The Convergence table's thermodynamic rows take their frame count from
  the thermodynamics' record (`findings.thermodynamics.samples`), and the
  Report page traces it there, not to the trajectory's frame count in
  `analysis_manifest.json`. The sentence under the table names the records
  only where an analysis recorded them: with none, it said the frame counts
  and means were the analyses' records, then that no record held them.
- The report's checks table says the fewest independent samples with their
  noun and the mean temperature as such, so the Report page traces both to
  their records; a mean temperature no record holds is said to be worked out
  there.
- A report mean its record says is not a measurement is given no error
  ("12.661 ± 0.026 nm², from 9 independent samples").
- A record whose image note is on its mean alone (`mean.solute_image`) gets
  its note in the report.
- Under a mean in contact with its own image in every frame, the report
  names what does not lift the bias ("A longer run does not lift ...", or
  "Neither a longer run nor replicas lift ..." where the reason names both);
  "Neither lifts ..." followed reasons naming one remedy.
- An extended study stopped after its pieces were joined and before their
  analyses and report had run is analysed when `fastmdx resume` carries it
  on (`did: analysed`). It was read as finished, its report of the first
  piece alone (0.4 ps of 0.6). The join writes `joined/analysis_owed.json`
  before the joined trajectory, taken away once the analyses and report have
  run. A study config that does not read is said, and left as it is, not
  replaced by the last piece's; the copy of the study's config a stopped
  analysis left is put back once and removed, not written over every later
  edit.
- `fastmdx resume` gives `production_done_before_ns` by the same length as
  `production_done_ns` (a variable-step study's by its clock), with
  `production_done_before_source`, so their difference is what it ran, and
  gives `production_done_ns` in every answer that ends well. Before was
  steps times the timestep: 1.2 ps beside 1.29 ps by the clock after a run
  of 0.33 ps.
- The Overview gives a variable-step study carried on in pieces its
  production by its clock, as the methods and `fastmdx resume` do: it said
  1.6 ps (steps times the timestep) beside their 1.29 ps.
- `fastmdx analyze --rerun` of an extended study copied without its files'
  times (cp, rsync, scp) analyses its joined trajectory, read with its own
  topology where the study is now. A first piece newer than its join was read
  as a study simulated again in place, and the first piece alone was analysed
  (4 of 12 frames), its result over the whole study's with no warning.
- A run given `setup_from` that writes only its analysis or report again
  records no setup skipped in its Manifest.
- A variable-step study whose first piece was stopped in its production is
  read by its clock. `recorded_stage_lengths` reads a study of that one piece
  by its checkpoint record's time, so `fastmdx resume` gives
  `production_done_before_ns` (it was null, "not recorded"); carried on, the
  Overview decides the clock from what that reading reads (`variable_step`),
  not the first piece's record, which such a piece never wrote: it said 6 ps
  beside the methods' and the resume's 4.87 ps.
- The GUI reads `resume.analysis_owed`: a study stopped after its pieces were
  joined and before their analyses and report had run is said interrupted,
  "Its analysis is owed", on the Overview, in All studies and on its
  timeline, with `fastmdx resume` as what would fix it. It said Completed, 8
  ps in 2 pieces, beside a report of 6 ps.
- A study stopped after its join by a version that wrote no
  `joined/analysis_owed.json` is owed its analyses where its analysis is not
  of the join: another trajectory, or, read whole, another count of frames
  than `joined/joined.json`'s. It was read as finished.
- `fastmdx analyze --rerun` that analyses an extended study's joined
  trajectory whole takes `joined/analysis_owed.json` away; every later
  `fastmdx resume` joined and analysed the study again.
- A study a resume or an extension is carrying on (its lock held by another
  process, or its run's process alive) is said running, never owed: while a
  resume joined its pieces and ran their analyses and report, the GUI said
  it stopped, "Its analysis is owed", and offered `fastmdx resume`, which
  was refused as still going.
- An analysis the person chose (`fastmdx analyze --rerun --trajectory`) is
  not taken for an owed one: a study with no `joined/analysis_owed.json` is
  owed only where its analysis is of a first piece, or of the join read
  short, and its config does not name that trajectory as chosen after the
  join. Such a study was said interrupted, and `fastmdx resume` replaced
  the person's analysis with nothing left of it; a resume that runs a
  join's analyses now saves the analysis there in `previous/` first
  (`saved_in_previous`).
- The health of a study owing its analysis, and of a piece stopped while
  carried on, names the study by its folder, not its path on this
  computer, since `/api/status` is answered beyond loopback. The fix for an
  owed analysis says what it does ("Run its analyses and report over the
  joined pieces"), not "carry it on from its last checkpoint", and names
  its subject once.
- The GUI decides a variable step from the first piece's record or the
  study's config before it reads the pieces' clocks; a fixed-step study's
  were read at every poll.
- A resume stopped in its own analyses and run again leaves the person's
  analysis it had saved there: only an analysis that finished (its manifest
  written) is saved in `previous/analysis`, and never one of the join over
  one saved before. The second resume put the unfinished folders there in
  its place. Its answer names each phase saved ("Its analysis from before
  is saved in previous/analysis."), not "the analyses and report" whatever
  was saved.
- A study carried on from another machine of a shared file system is said
  running: its lock is tried whatever machine its record names. The GUI
  said it owed its analysis and offered `fastmdx resume`, which was refused
  as still going.
- An analysis chosen after the join is told by the times its records hold
  (the study's analysis `started_at` against the join's new `joined_at`, or
  the last piece's simulation `finished_at`), not by the files' times, which
  `cp -r` or `scp -r` without them writes in copy order: a copy read an owed
  analysis of the first piece as Completed, and a chosen one as owed.
- `fastmdx resume` of a study whose chosen analysis had its report moved
  aside writes the report over it (`reported_only`), as the GUI says it
  completed; it ran the join's analyses over the person's.
- A resume starting in the instant the GUI tries a study's lock tries it
  again for some 100 ms, rather than saying a run is still going; the lock's
  file is read as the study's other records are (`record_access`), so a
  link out of the study is not read.
- `fastmdx resume` of an analysis chosen after the join, by an earlier
  version's analyze (its config giving the first piece's `production_steps`
  beside the whole `duration_ns`), writes its report from the study's config
  at its whole length, as the join's analyses run; it ended in a
  `ConfigError` traceback, with nothing on stdout under `--json`. A setting
  the config refuses is the answer (`ok: false`, `refusal`).
- `fastmdx analyze --rerun`, and the GUI's Analyze again, save an analysis in
  `previous/analysis` only where it finished, as `fastmdx resume` does (one
  reading, `replaced.analysis_finished`): one stopped part-way is removed and
  `previous/` left as it is. An analysis stopped in a resume replaced the
  person's finished one there.
- A resume stopped from the GUI in its analyses of the join is said owed
  them, with `fastmdx resume` (Run it) under What would fix it; it read
  Stopped, with only Analyze again.
- A resume that runs a study's analyses and report to their end says so in
  its record: after a stop from the GUI in them, it read "Stopped here in the
  analysis" when they had run.
- The report-only answer of `fastmdx resume` says `did: "reported"`, and
  names the command that chose the analysis, `fastmdx analyze --rerun
  --trajectory`.
- The GUI reads a study's lock (`.fastmdxplora-carrying-on`) in its held
  reads: refused, a study a resume held read as not held, and the Overview of
  every study a resume had carried on said "Not read" of it.
- `fastmdx simulate --rerun` and `fastmdx setup --rerun` save the simulation
  (and setup) they replace in `previous/` whatever the analysis did; where
  the analysis had not finished and `previous/` held an older one, they
  removed it. The report of an unfinished analysis is removed with it, never
  saved in `previous/report` beside an analysis that is not its own.
- The GUI's Analyze again says what is saved in `previous/` and that an
  analysis that did not finish is removed instead, in the words `fastmdx mcp`
  and the Agent are given (`again.saved_said`); it said the unfinished
  analysis would go there in place of the one saved.
- A study stopped from the GUI while a resume analysed its joined pieces
  says so in its health, and that part of their analyses had run; it said a
  wall time had stopped it before they ran.
- The docs' new lines on resume are in shorter paragraphs; asked "what does
  ligand pose do", the docs search found the setting's row no longer.
- A `continued` answer of `fastmdx resume` gives `production_planned_ns` with
  the extension it carried on (0.006 beside 0.008 done), and a `runs` answer
  each run's `production_done_ns`.
- Run again from a relative `--output`, a study's `resolved_config.yml` names
  its folder and its own frames by their absolute paths; what a phase run
  again replaces is said saved in `previous/`. A copied study carried on no
  longer names the original's frames in its config.
- `fastmdx resume` carries on an extended study stopped while its joined
  pieces were analysed. The analysis ran from the last piece's config and
  wrote it over the study's `resolved_config.yml`, with the first piece's
  step count from the study's record beside the piece's own length, and the
  resume was refused: "simulation gives 'production_steps' (2,000 steps)
  and 'duration_ns' (0.006 ns, 3,000 steps at 2 fs)". The analysis now runs
  from the study's own config at its whole length, which is in place before
  it starts and after it ends, each write whole; a copy beside the joined
  trajectory puts it back where the analysis is stopped. A resolved config
  no longer writes a recorded step count beside a length it disagrees with.
- A variable-step piece stopped at a checkpoint between its energy log's
  rows is read by its clock: each checkpoint's record carries the state's
  time (`time_ps`), read first. Its production was "not recorded", and its
  methods said so.
- A piece's `resolved_config.yml` that does not read as a config (a YAML
  list, a `timestep_fs` given as "2 fs", not UTF-8) leaves the study's
  summed production "not recorded", naming the file and why (a
  variable-step study's, read by its pieces' clocks, is still given);
  `recorded_stage_lengths`, and the methods and study pages that read it,
  raised.
- Clustering under an address-space limit (`ulimit -v`) holds BLAS and
  OpenMP to one thread, as `dimred` does, and records it
  (`findings.memory.threads`): an OpenBLAS thread whose buffer could not be
  mapped retried for ever, and a clustering the memory check allowed hung.
- The clustering memory check counts the map of the frames' RMSD matrix,
  plotted once the matrix is freed (`findings.memory.bytes_map`): at 2,000
  frames under a container's limit of about 100 MB, a clustering the check
  allowed, and the stride its refusal gave, were killed plotting it.
- A refusal for memory, clustering's or MDS's, says the need, the room and
  the three quarters of it planned on as numbers that read apart and in
  their order, in one unit (MB under 1 GB), the share computed from the room
  as said; it said 0.4 GB needed and 0.4 GB available, "0.1 GB, of which ...
  75%, 87.0 MB", and a need of 1.6 GB refused against a share of 1.7 GB.
  Sizes under 1 GB are said in MB wherever clustering says one.
- Under an address-space limit (`ulimit -v`), clustering and `dimred` plan
  on the address space they map past what the process holds once the
  libraries are mapped, which is before the room is read
  (`findings.memory.bytes_address_needed`, measured from the check in
  `fastmdx analyze`'s own process), on all of that room, read once as each
  analysis starts and said so, a refusal saying how much larger the limit
  would have to be and the part of the need past the libraries as part of
  it: a clustering the check allowed, and the stride its refusal gave,
  failed plotting its figures with `std::bad_alloc`, MDS failed to map its
  matrix and took PCA and t-SNE with it, and a very tight limit ended the
  process in OpenBLAS with no record.
- `dimred` plans PCA, MDS and t-SNE each on its own (t-SNE's neighbours
  grow with the frames) and refuses only those that do not fit, the others
  run and saved (`findings.methods_refused`); a constant planned for any
  methods refused PCA where it fitted and allowed t-SNE at 24,000 frames
  where its neighbours did not, PCA lost with it.
- A figure the memory runs out plotting, in `cluster` or `dimred`, is left
  out and said with what to set (`findings.figures_not_plotted`), and so is
  the map's data running out as it is saved (`findings.not_saved`), the
  other figures and files saved; the clustering matrix, or any projection,
  running out is refused as past the check, the other projections saved.
- Under an address-space limit too tight for what the libraries map the
  first time they run, clustering and `dimred` call no BLAS and plot nothing
  before their check, and are refused with their records, the libraries'
  share in the need (`findings.memory.bytes_libraries_not_mapped`): under
  `ulimit -v` 485000 to 520000 OpenBLAS retried its buffer for ever and
  `fastmdx analyze` hung with no record.
- A figure not plotted for memory whose canvas is the same at any stride
  (every figure but the map of at most 1,000 frames) is said with the room
  to add, not a stride: "Set `stride: 4`" was said for the dendrogram and,
  followed, it was not plotted again.
- `dimred` plans 6 MiB, 10 a scatter and 10 the landscape past the libraries
  (8, 10 and 14 before), as measured with the libraries warmed up only where
  they fit: PCA was refused after the clustering under `ulimit -v` 590000,
  where it ran. A refusal under `ulimit -v` says the margin the plan keeps.
- The note under a projection says each method refused in one short line,
  its whole refusal in the record (it was each refusal's text, the cgroup's
  path in it); a projection that ran out is said as having run out, not as
  "not run" nor as the memory left falling, and MDS's need by what sets it,
  its figures or its matrix. The Analysis page counts a section whose
  analysis was refused before it ran as "refused", and names the figures
  not plotted by their cards' titles.
- The Analysis page says a figure not plotted for memory in its section,
  counted beside its figures and with what to set; a refused analysis's
  card says what to set once, and "was refused before it ran" where it
  did not start.
- A clustering refused at any stride, and an analysis refused for fewer
  than three atoms to superpose on, end the command line as failures with
  their lines where the study named them; their words read as a run too
  short for the analysis, and it ended with exit 0.
- DBSCAN's freed lists of neighbours are given back before the map is
  plotted (`malloc_trim` where glibc is the allocator).
- The any-stride clustering refusal's first sentence stands alone; a results
  table showed only "... at any stride:".
- Making the clustering matrix symmetric past about 2,900 frames leaves no
  block resident after it: each pass's block came from glibc's heap and the
  last one freed stayed.
- Clustering collects the figures it closed before it plots the map, and its
  plan for the map (163 MiB at 1,000 cells) is counted from a clean start on
  Python 3.10, 3.11 and 3.13: on 3.13 the map ran out under `ulimit -v`
  600000 and a run peaked at 164 MiB against 145 planned.
- Under `ulimit -v`, clustering plans the address space on what runs were
  counted to map, a term once, a map cell and a frame (152 and 161 MiB at
  1,000 and 2,000 frames, 1.16 to 1.37 times what a run after the RMSD
  needs), not on the resident plan and a constant; its refusal says the
  margin kept at the frames counted nearest the run's.
- The hierarchical clustering's dendrogram and `hierarchical_linkage.npy` are
  the tree its labels were cut from, not a second linkage made from the
  distances after it (8 n^2 bytes more).
- The GUI says MDS was refused for memory below each projection that ran
  beside it, still shown when the card shows the figure, its settings without
  backticks, and the projection's PNG and SVG say it too, as the record and
  the report do.
- An analysis that was refused or failed has a card in its section of the
  Analysis page saying what to set, from its refusal, which the results
  table's link goes to; its card was in the grid hidden beside the sections,
  and said to re-run it.
- The dendrogram's heights carry their unit (nm) on its axis and in the
  GUI's CSV of it.
- Docs: "Across environments" in `docs/validation.md` said two preparations
  of one Config differ in their atoms; setup is seeded (`setup.random_seed`,
  drawn and recorded where none is given), so it now says to give the seed or
  rerun one resolved config, that the results are not compared, which keys
  are environmental, and that the input digest is read from `manifest.json`,
  where this release does not write it.
- `recorded_stage_lengths` and the methods tell a piece's config in a
  study's place by what it is (`resume_unsealed` set, the checkpoint a
  `segment-NNN.yml` beside it names, or a `resume_from` in the study or
  under a folder of its name), not only by the path it names: a study
  stopped during a resume's analysis and then moved, copied or reached
  through a link read NVT and NPT as 0 ns, and its methods left out the
  minimisation and the equilibration; a config whose `resume_from` is
  another study's checkpoint is the study's own, and its methods say the
  study it started from, by folder name where the checkpoint's layout is a
  study's (else "another study"), and either that production continued from
  it with no minimisation or equilibration, or that the run started from it,
  its minimisation and equilibration said as ever. A study named through a
  link is read from the folder it leads to; it read "not read" throughout.
  Where the study's own record is missing, the methods give the temperature,
  the friction, the barostat's interval and the frame interval its first
  piece's record holds, and the platform and precision its first piece's own
  live status gives; where the pieces differ, or the first piece's is not
  found, each piece's by its folder, the first piece's said not recorded,
  never a segment's said as the first piece's. A study stopped and not yet
  carried on is said to have stopped before writing its record, not "did not
  run". A clock's length keeps two decimals at every scale (0.50 ps, 10.02
  ps and 10.02 ns, not "0.5 ps", "10 ps" and "10 ns"), in fs only where it
  is under 0.005 ps. A variable-step stage of 0 steps is 0 ns. A stage whose
  live status or log is linked out, and nothing else gives it, is "not
  read"; a later piece's live status in the study's folder is not taken as
  the first piece's plan; a production read from the live status is said as
  the first piece's plan; `pieces` counts a piece linked out; and the
  methods name the pieces once and say the equilibration is given in steps
  only where it is.
- The simulation record carries each stage's length, `stage_lengths`: the
  NVT and NPT lengths of a study that left them unset, from the run's step
  counts and timestep, with the source of each ("set", "from steps and
  timestep", "not recorded"). They were `null` beside the step counts, and a
  script tabulating runs read them as 0 ("0/0/20 ns" of runs that
  equilibrated for 1.5 ns).
  `simulation.lengths.recorded_stage_lengths(study)` reads them from any
  study's records, older ones included: a length not recorded is None, never
  0; a variable-step integrator's stages have no length in time; where a
  length in ns and the steps run disagree, the steps are what ran, said so;
  a study extended in pieces gives their summed production and how many; and
  every mean an analysis recorded, one level down included (thermodynamics'
  by its samples, each entry saying its unit), gives the frames left after
  its equilibration discard, an analysis record not read or linked out of
  the study named; a variable-step run's production comes from the run's own
  clock, as the methods give it, and the run's own record gives it so. A
  piece stopped between checkpoints is read at the checkpoint the next piece
  continued from, never at its energy log's last line, which said 16.7 ps of
  a production that ran 13.3 ps; a last piece stopped is said to its last
  checkpoint. A study carried on in pieces whose first piece was stopped
  before writing its record is read from its `resolved_config.yml` where
  that is the study's own, a stage it leaves unset from the first piece's
  planned steps (its live status, else its log), then its first piece's
  record and its checkpoint's, `read_from` naming each: a variable-step one
  was given 12 ps where its clocks gave 9.96 ps, and a fixed-step one every
  stage and the timestep as not recorded. A study never carried on is not
  read from its config, which is what was asked, nor is one holding a
  piece's config, which gave NVT and NPT as 0. Its methods paragraph gives
  its protocol where it said the simulation did not run, and a record
  without its plan says its equilibration lengths are not recorded rather
  than leaving them out. A piece linked out of the study is "not read".
  Called on its own, it holds its reads to the study. See [the
  manifest](docs/manifest.md).
- Clustering checks its frame-by-frame RMSD matrix against the memory this
  process can take before it makes it: the least of the machine's available
  memory (psutil where installed, else `/proc/meminfo` or `os.sysconf`; on a
  Mac without psutil, the machine's total memory, said as such), its
  control group's limit less its usage (cgroup v2 or v1, a SLURM job's or a
  container's; its reclaimable page cache, `inactive_file` in `memory.stat`,
  not counted as used) and its `ulimit -v` or data limit less what it holds,
  the refusal naming the least ("the container allows", "this machine has",
  "the process may use"), the
  peak counted as resident memory measures it (17 n^2 bytes beside the
  matrix for an average or complete linkage, SciPy's own copy included).
  Past it, clustering is refused
  (`analysis.memory.matrix_too_large`), said in the log, leading with the
  stride that fits (`options: {cluster: {stride: k}}`, new), then the
  frames, the bytes needed and available, and last where the memory was
  read; the other analyses still run. A chignolin study extended to 128,000
  frames was killed by the kernel while clustering, a matrix of 131 GB and a
  copy of 66 GB. The matrix is made with no copies beside it where it was
  made with two, and k-means, Ward and DBSCAN on `features: coordinates`
  make none. `dimred`'s MDS is checked and refused the same way, before
  any of its methods runs (PCA, t-SNE or UMAP asked for beside it are run
  and their projections saved, the refusal recorded and said in the report;
  "every 2nd frame"), and makes
  its matrix as clustering does, without the five copies of it it made.
- The frame-by-frame RMSD matrix is made symmetric with one block of it
  beside it at any n, halved in place and freed before the next. On Python
  3.13's NumPy `0.5 * (a + b.T)` held two, so up to about 2,900 frames,
  where the block is the whole matrix, making the distances alone peaked at
  24 n^2: k-means, Ward and MDS, counted at 16 n^2, and single linkage, at
  21, took more than their check planned on (25 n^2 on GitHub's
  ubuntu-latest). Past them, on any Python, the last block was held while
  the next was made. The estimates are unchanged.
- Clustering no longer writes the frame-by-frame matrix twice:
  `hierarchical_distance_matrix.npy` is gone (the dendrogram is the
  linkage's), and `cluster_rmsd_matrix.npz` holds the map of time against
  time at most 1,000 cells across, its rows and columns averaged in blocks
  of frames, the block said in the figure's title and the report's caption,
  the last block drawn as wide as the frames it holds.
  The figure, the GUI and the report read that one file; a study clustered
  before is read as it was, its whole matrix averaged as the GUI reads it, a
  few rows at a time, never held whole. The whole matrix is written only with
  `save_full_matrix: true`, its size said in the log first.
- `fastmdx analyze --exclude-analyses ...` runs: the flag's setting is
  `exclude`, and it was copied onto explore's `--exclude-phase`, so the
  command stopped with "--include-phase and --exclude-phase are mutually
  exclusive". The help of `--analyses` and `--exclude-analyses` (the
  schema's) says the image check joins a listed plan, and what excluding it
  leaves unchecked. The study's `resolved_config.yml` then holds the
  analyses left out (`exclude`), not also the plan they resolved to
  (`include`, in the analysis manifest), which the loader refused beside it,
  so `fastmdx report` and `fastmdx analyze --rerun` on the study stopped; a
  record written with both is read as the plan that ran.
- The estimate of what setup will build keeps a given `solvent_padding_nm`
  of 0.0 (the schema's least) where it read it as unset, now 2.0 nm.
- The project bundle holds results and records, not working matrices: the
  clustering's whole matrix, and any matrix the analyses saved past 100 MB,
  stay in the study's folder, listed with their sizes in
  `left_out_of_bundle.txt` inside the bundle and in the report. A
  chignolin study's bundle was 7.3 GB.

- An Analysis cell says no frame count until the analyses' records are read,
  then the count its own analysis read: the thermodynamics cell said the
  trajectory's 6 frames over a state log of 20.
- Insertion codes are read afresh for each topology: a structure read after
  one with an insertion code (GLY 184A) in the same process, as in a batch
  run in process or from Python, had that code wherever an atom had the same
  serial, name and number, and one with none read as having insertions.
- A presenter made inside a batch run in process is set aside when the run
  ends: a single run after a batch in one Python session said nothing.
- An asparagine whose ND2 a LINK bonds to a sugar takes no second sugar by
  distance: a second NAG near it was read as a second glycan on the same
  asparagine. It is asked about as a free sugar.
- An RDF whose r_max is less than one bin says there is no curve to plot.
- A run stopped as asked is "To carry it on" in the status strip's link to
  its card and in the Problems list, as on its card.
- A printed page leaves out the "Skip to the page" link, which printed over
  the foot of the first sheet.
- All studies says why a study did not open only while it holds: a hold of
  the page's own (unsent Agent words) is not said on the card drawn again,
  and the server's answer is not said again once the page is left after it.
- Tests: the Overview's line of a study opened after one with a live
  record, All studies listed once, the study strip moved by the wheel
  through a redraw; a job's processes are waited for in /proc.
- An analysis orchestrator built before another and run after it runs on
  its own insertion codes: the second one's read cleared the first one's,
  and its RMSF had two residues numbered 184.
- Of two sugars near one asparagine's ND2 with no LINK, only the one whose
  C1 is nearer is read as its glycan; the other is asked about as a free
  sugar. Both were read as glycans on that asparagine.
- The Agent's answer for a stopped run that was never analysed sends a
  person to "To carry it on" on the Overview, as the card is titled.
- The Problems list says once that a run stopped in NVT wrote no
  checkpoint: its fix said it again.
- All studies' table says why a study did not open on a line of its own
  under the row's buttons, wrapped, and fits the table again: said on one
  line beside them, it widened the table past its column (1440 px with the
  side panel open), and stays shown with the pointer away from the row. Where
  the table is narrower (1100 to 1280 px with the side panel open) the row's
  buttons show only on hover, and the reason with them, as on main. A
  hold of the page's own is still said beside Open until the list is drawn
  again after it has passed, as on main.
- Tests: the Analysis page's count is unsaid until the study's results are
  read; CI installs poppler-utils on the leg that runs the printed Report's
  test.

- A study just started no longer shows the last study's length, wall time
  and last update under its name on the Overview until its own first
  status arrives.
- The NVT equilibration's box, in ns, said "Not set: 500 ps"; it says
  "0.5 ns (500 ps)", so the number read is the number to type.
- A run stopped before production is priced at the speed its
  equilibration measured, not "no speed has been measured here". A run
  stopped as asked is under "To carry it on" rather than "What would fix
  it", and says it wrote no checkpoint once, not twice.
- The New study form's results folder says its timestamp is UTC, as the
  docs do: the folder read 23:48 beside a log at 16:48.

- New study: a spelling offered for a refused value, once pressed, takes the
  refusal's mark off its field at once.
- An older answer about your machines no longer replaces a newer one (or
  its reason a study built in the form cannot be sent).
- The strip of open studies keeps the open study's tab in view when a tab
  before it changes width, until the strip is moved away from it; All
  studies says why a study did not open on its card or row drawn again
  while the answer was on its way.
- The test legs on macOS have 90 minutes.

- A sugar bonded to an asparagine where the deposition has no LINK record
  for that bond (its C1 within 2.8 A of the asparagine's ND2) is read as the
  first sugar of an N-glycan, and said to be bonded by distance: 1HZH, an
  IgG1, was refused as two sets of free sugars and now prepares. A sugar
  only in contact with an asparagine is still asked about.
- Setup's check that every atom has a positive mass reads the OpenMM units
  `prepare_system` was given, not OpenMM's own a second time.
- The GUI says a plot is plotted and a molecule rendered (Compare, a map's
  picture of its cells, a plot's Save, All studies' pictures), and a
  replica's withheld mean not determined; the Timeline's note is on the type
  scale.
- The Report prints whole: the status bar's styles held the page to the
  window's height in print as well.
- New study's steps 2 to 5, waiting for a starting point, are no longer
  faded below the contrast both schemes are held to; they are inert and say
  in words that they wait.
- The strip of open studies is the centre column's top bar, as high as the
  side panel's tabs and the sidebar's name, its rule on their line.
- A study of runs' Analysis page says its runs' analyses once the study's
  state arrives, whether its results were read before or after.
- All studies: a card's tags, note and a tag half typed stay while the
  cards are drawn again; tags saved while a list was being answered show on
  the card listed now; a list read again is of the folder asked for, not
  the workspace; the page opened on All studies lists them once; on a phone
  its heading is its name alone.
- A Viewer view chosen before the page's first state arrives stays chosen.
- Tests: each test has its own insertion codes and presenter; the coverage
  leg runs the tests that drive no browser on every core and the browser
  tests one at a time after them; tests held to what the code now does.

- Settings' This folder says the restraints and the dispersion correction
  as they are now: restraints written as blocks are shown as the file holds
  them and changed by hand (the box showed them as text, which a change
  there would have written back as one selection), and the dispersion
  correction left unset is as the force field was developed, not "none".

- A defaults file that sets a setting of one study is refused, as one that
  sets `systems` is: a folder's defaults say how studies are run, never
  what is simulated or which study's files are read. The study one
  continues or is prepared from (`simulation.resume_from`,
  `resume_unsealed`, `extra_ns`, `setup_from`, `prepared_from`), the files
  it analyses (`analysis.trajectory`, `analysis.topology`), its
  structure, ligand, mutations, chains and model (`setup.fixed_pdb`,
  `ligand`, `mutations`, `chains`, `model`), where its starting
  coordinates come from (`setup.ligand_pose`) and every setting that names
  one structure's parts (`setup.ligand_net_charge`, `ligand_name`,
  `ligand_resname`, `residue_states`, `mutation_chain`,
  `membrane_center_z_nm`, `simulation.dashboard_ligand_resname`, and the
  biasing blocks `umbrella`, `steered`, `metadynamics` and `plumed`) were
  taken by every new study made in the folder: `mutations: [L99A]` mutated
  every protein, and `ligand_net_charge: -1` gave every ligand that charge.

- A defaults file is refused, each with words of its own, where it sets a
  structure oriented by hand (`setup.membrane_orientation_checked`, which
  turned off the membrane's stops, so every new membrane study had its
  bilayer built across its own structure at whatever angle it lay),
  residues to highlight by number (`report.region_highlights`), one
  study's title (`report.title`), a restraint of kind distance, angle or
  torsion in `simulation.restrain`, or an analysis's option of one
  structure in `analysis.options` (`pair_distance.selection_a` and
  `selection_b`, any analysis's `ligand_resname`,
  `pl_interactions.ligand_net_charge` and `ligand_chemistry`,
  `order_parameters.reference` and `reference_exclude`,
  `bfactor_comparison.structure`, `thermodynamics.state_csv`): every new
  study measured the distance between the lab's residues 10 and 50 in its
  own protein. Position restraints on a selection and the selections
  every structure has stay a lab's, and the biasing blocks' refusal says
  they bias one study's system along variables chosen for it. One given as
  nothing (`membrane_orientation_checked: false`, as a full config writes
  it, or `report.title: null`) is refused as that.

- New study says a defaults file that is refused, and why, above the form,
  with the way to Settings' This folder: the form showed FastMDXplora's own
  values with nothing said, so a file refused for one setting dropped all
  its values silently, and the study was refused only once it started.

- New study says when the defaults file changed since its form was drawn
  (in This folder or put right), with Read the defaults again, which draws
  the form from the file as it is: the fields said "Your default 6.5"
  while the run took the file's 6.8, beside a note that could say the
  opposite. A file refused since is said as refused, as on opening, and on
  a phone the note is brought into view, where New study opened as far
  down as This folder was left.

- Bound beyond loopback, `/api/schema` sends no folder defaults and no
  refusal of them, as `/api/defaults-file` refuses the file there, and the
  config `/api/config` hands back is drawn from FastMDXplora's own values:
  anyone on the network was given the file's values and, for a refused
  file, its path, and New study said them.

- A change saved in This folder is shown set while the file is read
  again: a read answered after it, with the file as it was, drew the row
  empty and unset although the file held the value. A value set with
  Enter is sent once, so Undo takes it back: it was sent again as its row
  was drawn, and Undo put back the value just set.

- Analysis at 390 pixels: a quantity the same in every frame wraps between
  its name and its value, where it scrolled the page sideways.

- In a window 720 pixels tall, the Agent beside the page shrinks its
  opening words and scrolls them: they pushed its box and the line under it
  under the status bar.

- The Agent's mode and GPU-hour ceiling are saved as they are chosen: a
  reload put the Agent back in Seeker with no ceiling, whatever was set.

- A study run until what it asks is determined lists its rounds in its
  Timeline: the production each judged and what was decided, a stopped
  round said by what stopped it (an analysis that recorded no mean, Ctrl+C
  or a signal, an error while the runs were extended) and "not recorded"
  where its record does not say, never "an extension failed" whatever
  stopped it. A round's record gives no time, so it is placed by the
  recorded times of the steps around it, not below the oldest step.
- Compare's Settings that differ, and the Timeline's rounds, say a length
  under 1 ns in ps ("250 ps", not "0.25").
- Replicas prepared from different models of an ensemble (`setup.model`)
  are said to be "started from different models of the ensemble", not to
  "differ only by random seed": in the aggregate's and the written
  comparison's reason, on the Compare page, the runs' table, the Overview,
  the plan and a stopping rule's verdict, all from one function
  (`batch.aggregate.how_replicas_differ`). How they are aggregated is
  unchanged.
- Two replicas whose means are the only two read for a quantity are no
  longer said "resolved" against their own errors: their spread is set
  against those errors as the study's replicas are aggregated
  (`spread_against_own`), and "only these two runs' means were read" is
  said only where the study has more runs.
- A run killed, or ended by a signal without writing its end, is said
  "Stopped without finishing" in its Timeline, with the stage and step it
  reached, never as finished at its last recorded step.
- A study of several runs' Overview offers no box to choose a run to
  compare on a GUI bound beyond loopback, where Compare is not answered.
- A toast is shown clear of the Agent's composer and Send: at the Agent's
  left beside a page, and at the top on the Agent page and where the Agent
  takes the whole width.
- A study of one run renamed, copied or unpacked under another name has
  its rounds placed in its Timeline by when they happened, not listed
  below the oldest step.
- A study of several runs' Overview, on a GUI bound beyond loopback, names
  each run as text: opening one switched study, a post the server refused.
- What stopped a round is said by one function
  (`stopping.round_decided`) in the Report's table, its methods and the
  Timeline, from the record: a round now records what stopped it
  (`stopped_by`), and an older record is read as before, "not recorded"
  where it does not say. The last round of a study still said running is
  said as extending, and that the record does not say it finished.
- A replica's methods say the start it shares with its replicas as they
  differ, read from its campaign's sweep: replicas from the models of an
  ensemble are no longer said "started from one structure".
- A plan's replicas are said in one line from every axis that makes them
  replicas: 3 models with 2 seeds are 6, each with a seed of its own.
- Compare counts a study's runs by those it plans, not those written so
  far, and says two replicas read alone without the error it calls too
  tight or the rule for two measurements.
- A run swept over its length is named by it in ps under 1 ns in Compare
  and the runs' table ("duration 250 ps").
- A study run until it is determined and stopped without finishing is said
  so on its Overview's card, never "Still running", with its lengths, and
  those of a stopping rule's record, in ps under 1 ns.
- The Timeline lists rounds placed at one time newest first, and says a
  run killed in a piece by the piece's number.
- A run of a study of several shows its methods in the GUI again: its
  study's batch manifest is read for it, only where its start is shared
  with its replicas and its campaign's rule was read, and a record refused
  is said as what it is, a link only where it is one.
- Each round of a stopping record keeps its own sentence; a study resumed
  and stopped before its rule was applied again says so as its own end in
  the Timeline, the Report and the methods, never as its last round's
  cause.
- The Viewer's timeline marks each round as the Report and the Timeline
  say it, and its overlay says a time under 1 ns in ps.
- A study killed in its first piece is said so on its stopping card, with
  every run killed named as every page names it.
- A stopping record still saying running is said "Not finished when this
  was written" in the Report and on the card, never "Still running"; the
  card says it running only where its process is known to be.
- The Report's table of rounds gives production in ps under 1 ns, and a
  record written before says its lengths so where it is quoted.
- A round that began no piece is placed in the Timeline after the analyses
  and report it judged.
- The stopping card reads only the study's own records, beyond loopback
  too: its record or batch manifest linked out of the study is not read,
  and said not read.
- A resumed study stopped when asked before its rule was applied again is
  said so on the stopping card and in the Report, as in the Timeline and
  the methods, and its record is written so.
- A run's process record says when its process began, in ticks since the
  machine booted, and a process is the run only where its number and start
  match: a live run stays running when the clock is stepped, and a number
  given to another process since is not said live, adopted, counted as
  going in the workspace or signalled by Stop, which says why. A record
  written before is judged by its arguments, and by when the process began
  only where it has none.
- The stopping card says how each killed run ended where they ended
  differently.
- `/api/runs-compared`, the app state's runs and the run's study, and the
  GUI's adoption of a run read only the study's own records: a batch
  manifest linked out of the study is not read, its runs named by their
  folders, and a process record linked out names no run of it.
- The stopping card says a record it did not read: its own record as "Not
  read", and a batch manifest or process record in a note under it.

- A joined run's drift between segments counts every ordering of up to
  seven segments, and the mirror of the observed order always counts as
  extreme: on four segments the verdict had turned on rounding. A segment
  withheld for drifting within itself is said to be, not reported as an
  unresolved correlation, and the joins of a series with missing values
  stay on their frames, in the report as well. (Three or four segments
  still cannot be called drifting by this test; that is being worked on.)

- An umbrella study's barrier is a peak standing above the curve on both
  sides by 2.5 kJ/mol and by twice the error of that rise, not the curve's highest
  point: along a distance a plain well 20 kJ/mol deep reported its plateau,
  or the wall at the first window, as a barrier. The highest point is still
  given, and whether it is an end. On a full turn tiled by the windows, and
  sampled in every bin, the ends are neighbours, for barriers and for wells (a torsion's trans well
  at +-180 degrees); a partial arc whose windows' tails wrap is not read as
  a turn.
- An umbrella study's binding free energy is no longer refused on sound
  data. The curve ran past the outermost windows into bins only one
  window's tail reached, and WHAM treated the density as flat across a
  bin; the bulk check read exactly those bins, and on windows drawn from a
  known answer it refused two studies in three, the rest 0.2 kJ/mol off.
  Along a distance the curve now stops at the last window's centre, WHAM
  solves on a grid eight times finer with each window's bias averaged over
  a bin, and on the same test the binding free energy is not refused and
  its mean over studies lands within a few hundredths of a kJ/mol of the
  closed form.
- A bin no sample reached is said where it is (inside the bound range, or
  where the bulk reference is read) rather than refused as "no population
  above the bulk reference"; one at the wall the ligand cannot enter is
  taken as holding nobody.
- Along a distance the PMF figure and its summary show W(r), the
  potential of mean force, flat where nothing interacts; the
  distribution's free energy, which the binding integral uses, stays in
  `pmf.json` and beside it in the data file, and its summary is read off
  W(r), not off the distribution's wall at the first window.

- A mean whose frames still trend is withheld when the trend is large
  against its own error, not only against the frames' spread. That bar did
  not tighten as a run grew: on frames 500 inefficiencies long under a
  decay of one spread over half the run, every mean was called determined,
  a median five errors from where the decay was heading; about two in five
  are now withheld, a stationary series in about one in a hundred. Counted
  as the stopping rule's third remedy in
  `preregistration/stopping-calibration.md` and adopted on its third
  held-out set, with two cases relaxing over 30 ns that no test within a
  run can see, as the report of a study run until it knew now says. It
  lowers how often a wrong mean is given; it does not make the ones still
  given right.

- A study is checked whole before it runs, as the weekly test of 10-20
  found it was not:
  - a system entry's phase blocks are checked as a top-level block is (a
    misspelt setting there ran at the value it meant to change), and keys
    other than `system`, `id` and the phases are refused;
  - each swept value is checked against its setting (`setup.ph: [25]` was
    prepared at pH 25), a value repeated on an axis is refused, and so is
    an axis a system entry also sets;
  - a setting given a number it cannot be is refused: a timestep of 0,
    negative steps, an interval under 1 or longer than production, a
    hydrogen mass at or under hydrogen's own or over four times it, a negative
    pressure in atm or friction, an analysis's `last` at or before its
    `first`, under one worker, and NaN or infinity anywhere, analysis
    options included; setup refuses a system it built with a mass at or
    under zero;
  - a misspelt analysis option, `forcefield` beside `force_field`,
    `include` beside a different `include_phase`, a length given in steps
    and in ns that disagree, and a sweep of one spelling where the study
    sets the other are refused with the Config, not part-way through the
    run; a recorded `forcefield: auto` beside a list replays;
  - an error OpenMM raises that is not about the numbers is said as it is,
    not as an unstable simulation.
- Your defaults fill only what the study leaves unset: a study's
  `pressure_atm`, `*_duration_ns`, `force_field` or `keep_heterogens` is no
  longer overridden by the other spelling in `fastmdx-defaults.yml`, and a
  default a system's own value replaces is not recorded as the reason.
- `fastmdx config` writes `agent`, `agent_model`, `budget_hours` and
  `decisions` commented out: a study made from the full template was
  recorded as drafted with an AI model, with a budget and a reason for its
  pH that nobody gave. Its help lines start with `##`, and each of a pair of
  settings says to use one or the other.
- A system setup cannot read and a selection that does not parse are
  refused before a run by `fastmdx explore`, its `--dry-run`, the GUI's
  Check it and `check_study` alike, where setup reads the system (not from a
  prepared one), and `save_study` saves none of them.
  `refuse_what_can_be_seen` is given beside `validate_config` for a script.
  `--dry-run` prints what is worth knowing before a run, as
  Check it does, and says an interval that leaves production's last steps
  unsaved. A run fails (exit 1) when an analysis its Config names failed,
  never for too few frames. Setup given
  a sequence it cannot build fails, saying so. `fastmdx config -f` into a
  folder that does not exist says so in one line.
- A study with `budget_hours` runs its own phases in each stage and records
  them; with a phase list of its own it was refused for setting both
  `include` and `exclude`.
- The Config Builder shows and runs the study your defaults make: its plan
  says each system's value where systems differ, its file holds what your
  defaults give, so it runs the same study where there are none, and
  FastMDXplora's own value typed over yours is kept; its header says your
  defaults are written in, and its command leaves their reasons to the
  file. A default some systems
  took is recorded as the reason in their runs only. Full config ticked runs
  the full file.
- `fastmdx gui` with no study open puts new studies in the folder it was
  started in, reads your defaults and relative paths from it, as the
  preview did.
- Check it judges a Config as Run as it stands runs it (no systems, or a
  stopping rule on an analysis that is not one, no longer "Runs."), and Run
  as it stands writes to the Config's own `output:`.
- The plan names the pressure the run is given when bar and atm are both
  set, in the Builder and in `check_study`. `check_study` and `save_study`
  say what is worth knowing.
- The Builder asks for PDBFixer only where setup repairs a structure, takes
  back the folder of a Run it refused, says "2 ns → 0.002 ns" for a length
  changed, refuses a timestep of 0 on its box, shows the Mode a Config's
  workers give, tells a person what to add to a Config with no system, and
  lets its verdict and empty boxes be read whole at every width.

- `verlet` and `variable_verlet` are refused: they have no thermostat, and
  every stage of a run holds a temperature, so the NVT stage and production
  were constant-energy dynamics (a "300 K" peptide in water ran at 169-181 K)
  with a barostat over them, while the methods said "at 300 K with a friction
  coefficient". Checked per run (a sweep or a system's own settings, the run
  named) wherever a config is checked and the simulation runs; an older
  study's record is still read and reported, and its Methods say the stages
  ran at constant energy with no temperature held.
- `brownian` is refused below the friction its step needs, 2 kT dt / (m s^2)
  with a hydrogen's random step s held to 0.01 nm (about 100 per ps at 2 fs
  and 300 K): at the default 1 per ps it went to NaN within 50 steps.

- Each restraint is held at its own force constant. The release ladder was
  written into every restraint as it stood, so a position restraint asked for
  at 200, a distance at 500 and a torsion at 50 kJ/mol/rad² all ran at 1000,
  500, 100, 0; now each is stepped down in the ladder's proportions, and one
  given no constant runs at the ladder's values as before. With
  `restrain_production` they are held at full strength throughout instead of
  being let go during equilibration and taken up again at 1000 when
  production began (a ladder other than the default is refused beside it, as
  it would not be used); without it production is free whatever the last
  step.
- A distance, angle or torsion restraint given no `target` is held where it
  is in the prepared structure (it was held at zero: two atoms pulled onto
  each other), measured as the nearest image in a periodic box, and the value
  is recorded; the distance, angle and torsion forces measure the nearest
  image too (a ligand wrapped a box away was pulled through it). A target
  outside its coordinate's range (an angle in degrees) is refused. An angle's or torsion's atoms are
  taken in the order an `index` selection writes them (they were sorted).
- One force constant is one spring: every kind is E = k x² with no half, and
  the torsion is 2k(1 − cos x), which was k(1 − cos x), half as stiff as an
  angle given the same number. Said in the docs, the schema and the methods,
  with GROMACS's and PLUMED's ½ k x² beside it.
- The long form of `restrain` documented in the guide is accepted in a study
  file (it was refused as "should be string") and read when the config is
  checked: a key a restraint does not take, a negative force constant, a
  target on a position restraint and a ladder rising above its first step
  are refused, in a system entry and a sweep value as in the study's own
  block.

- CHARMM36 runs without the long-range dispersion correction its file turns
  off. Every run passed the correction on, OpenMM takes that over
  `charmm36.xml`'s `useDispersionCorrection="False"`, and CHARMM36 systems,
  bilayers among them, ran with an isotropic tail their lipids were fitted
  without (-75 bar in CHARMM water at 1.2 nm). `dispersion_correction` now
  defaults to the force field's scheme: off for CHARMM36, `charmm36_2024.xml`
  included (it says nothing, which OpenMM reads as on), and otherwise as the
  files leave it, on for AMBER (OpenMM's default). A stated value wins, and
  the value used is recorded.
- An explicit `force_field` list takes the cutoff scheme of the family its
  files belong to: AMBER files listed by hand were switched at 0.9 nm, which
  `amber14` by name is not, and CHARMM36 files ran at 1.0 nm rather than 1.2.
  A list of no one family takes OpenMM's own default, no switch, and says so.
- The Methods state the Lennard-Jones treatment (switch and tail correction),
  and that `charmm36.xml` is an older CHARMM36 release, without the
  CHARMM36m protein parameters.

- `amber-fb15` runs with TIP3P-FB (`tip3pfb.xml`), the water AMBER-FB15 was
  developed with, rather than plain TIP3P, and the records, the Methods, the
  slides and the GUI name it. A study prepared before keeps its recorded
  `force_field` list, and so its TIP3P, when it is run again.

- An analysis handed a trajectory with molecules split across the box makes
  them whole first, as the loader does, and says so: given straight from
  `md.load`, a rigid body wrapped atom by atom read an RMSD of 2.7 nm. The
  loader measures once that what it hands on is whole, so the analyses need
  not, and makes a box of solvent alone whole too (MDTraj found no anchor
  in one and left it split).
- `rdf` and `coordination_number` stop at half the cell's shortest lattice
  vector, not half its shortest edge (the same for the boxes setup builds;
  past it in a squashed cell an ideal gas read g = 0.74), and the
  centre-of-mass minimum image searches two cells out (it was 0.115 nm long
  in such a cell).
- `rdf`'s first peak and `coordination_number`'s `cutoff: rdf` are judged
  against the scatter of g(r)'s own counts in each bin (each distinct pair
  once, the larger of the counting noise and the spread over frames, widened
  by the frames' correlation), at a bar set by how many bins are searched:
  `rdf` reported a first peak on 15 ideal gases out of 15, and an FCC
  crystal's first shell was refused. The cutoff is the first dip clear below
  bulk that the curve climbs back out of to bulk, on g(r) smoothed over
  0.035 nm, rather than the lowest point anywhere after the peak. Where the
  trough is level, as the gap between a crystal's shells is, its middle is
  taken (FCC reads 12 and rock salt 6 at thermal spreads of 0.002 to 0.01
  nm). It is refused where there is no trough, where the minimum is not
  located to within 0.1 nm and the count changes across that, where the two
  halves of the run put it outside the stretch the whole run allows, and
  where neither half finds one: O-O in 1 M NaCl (read before at 0.383 nm,
  the second half of the run giving 0.349) is refused at every length of
  run. The stretch the minimum could lie in, the count across it and the
  cutoff from each half of the run are recorded and said. A gas moving 0.002
  to 0.01 nm a frame over 50 frames is correlated beyond what the run can
  show, and is still accepted now and then (4 of 640). More frames are
  needed to resolve a minimum than before: TIP3P O-O reads at 60 frames of a
  564-water box and not from its first 30.
- `rdf` refuses a `bin_width` or `r_max` that is not a positive distance, a
  range under one bin, and a frame whose cell is empty or not a number, as
  `coordination_number` now does with an explicit cutoff too.
- Wording and records: the H-bond criteria's defaults and citations
  (`hbonds`' occupancy threshold; the 3.5 A rule no longer credited to
  McDonald and Thornton, whose HBPLUS limits are wider), DSSP's loop letter, the omega
  column's residue, the native frame of the Q value, `dimred`'s MDS and
  `cluster`'s embedding, a united-atom lipid's refusal, the thermodynamics
  ensemble without a volume column, `start` on the trajectory's clock, how
  the RMSF is fitted, and the GUI page's count of analysis options.
- `bfactor_comparison` and `ligand_rmsf` leave out the equilibration, as
  `rmsf` does (`start`, `equilibrated` by default, recorded under
  `findings.frames`, said on the figures). The B-factor comparison read every
  frame, so a loop relaxing 0.4 nm over the first fifth of a run read 57%
  higher there than in `rmsf.dat`; the ligand RMSF read 1.7 times the
  fluctuation of the settled frames for a ligand still settling, and now
  starts once both the receptor's RMSD and its own, in the receptor frame,
  equilibrate, saying so where that leaves out more than a third of the run.
- A study of several runs reads the same state in the sidebar, on its
  Overview and in All studies, from one derivation of its runs' states
  (it read "Unknown" in two places and "completed" in the third). Its runs'
  dots are coloured by their state, and each run is named by what sets it
  apart ("seed 1", "temperature 310 K") in the sidebar, Runs compared and
  the runs played together, its folder on hover.
- The replicas' comparison no longer says the spread is "within the factor
  of 2" of "a predicted nan" and "supported by repeating it" when no run
  could estimate its own error: it says there is nothing to check the
  spread against. A prediction from some of the runs says how many.
- The report's Methods name the structure file, not the folder it was read
  from on one computer.
- Runs compared keeps each run's name in view as the table scrolls, and
  shades the edge where more columns lie. A run shorter than a nanosecond
  is plotted in picoseconds there and in each analysis's chart.
- The Analysis page of a study of several runs says its runs' analyses are
  compared below, not "no analyses yet".
- The Overview's charts button is named for what it does, "Show every
  chart"; it was "Reset zoom", and the charts have no zoom.
- The Viewer's Spectrum colours each chain from blue to red by a residue's
  place in it. A chain numbered from 70 was drawn all red.
- New study opens the Config Builder alone; the Agent beside it opens when
  asked.
- Choosing a study far down All studies no longer throws the page back to
  its top: the boxes are said again, not every card drawn again. Back from
  Compare, or All studies again after opening a study, returns to where the
  page was, with its search.

- The Viewer names the frame of the trajectory it shows from a finished
  run ("trajectory frame 1,234") beside the counter, in the overlay and in
  the per-frame panels, and gives its time, there and in the charts' hover
  boxes, to as many decimals as tell it from the next frame. On a narrow
  page each part of the label stays on one line.

- A chart's hover box fits its text: a long value or hint wraps inside
  the chart instead of running past the box.

- The Analysis page shows its charts as soon as the results arrive,
  without waiting for the trajectory and structure details the Viewer
  reads.

- Choosing a point on an RMSF chart, a contact or interaction bar, or a
  secondary structure cell selects that residue in the Viewer by its
  chain, number, insertion code and name, so a number two chains share is
  no longer guessed. A row that matches no single residue says so and
  selects nothing. An atom RMSF chart is labelled by atom and selects the
  atom it names, and the Agent is told which atom is selected.

- A view saved, or written as a scene, at a frame opened from a chart
  keeps that source frame and its coordinates, and opens at it again. It
  keeps which trajectory the frame is of: once that trajectory has been
  extended, joined or written again, the view says so instead of opening
  another frame of the same number. A source-frame scene of smoothed
  coordinates is refused, and writing a scene no longer rewrites the
  frames the Viewer was sent.

- The RMSD matrix names the frames each of its cells stands for from what
  its file records: a file averaged in blocks of frames (its `block`) has
  each cell said as its block's frames and none opened as one frame, and
  a file whose frames do not fit its cells names none.

- A point on an analysis chart opens the trajectory frame it was
  computed from. Before, the nearest of the few hundred frames the Viewer
  plays was opened. A frame the Viewer does not hold is read from the
  production trajectory, fitted as the Viewer fits its frames, and placed
  among the playback frames in time order. An RMSD matrix cell opens its
  row frame on a click and its column frame on a Shift-click, and a cell
  that averages groups of frames says which. A drag along the series under
  the Viewer follows the frames it holds, and the frame where the drag
  ends is read. The per-frame panels (backbone angles, contacts, pocket)
  say they have no value at a frame read so, rather than show another
  frame's. Fitting or smoothing the frames again keeps them and that frame
  in step: the frame is read again fitted the new way, and smoothed frames
  show the nearest frame sent instead. On Windows, writing the record of
  the frames sent is tried again for a moment where another request is
  replacing it.

- The Viewer's playback counter counts the frames loaded, from 1. While a
  study runs, a snapshot's integrator step is shown beside it rather than
  read as its frame number. The counter, the
  slider and the overlay change only once the frame they name is on screen;
  a frame that cannot be rendered leaves them as they were and says so. A
  trajectory of one frame is shown without starting a playback timer.

- A frame opened from a chart or a saved view is named on the counter once
  it is drawn: the frame shown before it was given against the new total
  for up to two seconds.

- A frame that cannot be opened (its trajectory not read, named in a
  trajectory since changed, or the GUI busy preparing others) is said in
  the page's notice as well as read out. A residue chart whose structure
  was not read says so in its hover box, and a figure says it under its
  plot, rather than that no residue matched.

- A residue profile's points and measured squares are drawn whole at both
  ends, and its line no longer joins one chain's last residue to the next
  chain's first. A source-frame scene whose topology holds other atoms than
  the frame read is refused.

- A series chart whose newly opened study has no such series shows the
  card's figure again, and a range chosen on a chart is forgotten when
  another study is opened.

- The Viewer of a study whose frames were not read says so in its playback
  note, and goes on saying it; its overlay waits for no frame once the run
  has ended, and Play says why nothing plays.

- A refused frame is read out once, the notice showing it without saying
  it again; a frame whose frames could not be loaded is said in the notice;
  a live frame's time under 1 ns is said in ps on the overlay; a drag along
  the series track selects no text of the page.

- The Runs panel says a run linked out of the study was not read, not that
  it has no trajectory yet; the maps over the frames are offered only where
  the frames were read, as Motion and Pocket are; the pocket's frame time is
  said in ps under 1 ns; the frames' pieces linked out of the study are said
  in the notice as the frames are played whole.

- A running study is named in the tab's title and its end notice from its
  first status, even where its results are not read with it; the name is
  read from the study's own manifest, and one linked out of it is not read:
  the study is named by its folder, as its results name it. A study with no
  manifest yet (a run just started) is named by its folder, not by the
  system of the study shown before it. A study started from the Config
  Builder leaves no draft of itself for the page opened next. A conversation
  a run took to its study is not the one written in by a page still on the
  study it was started from (opened there again elsewhere as the run
  started): that page shows its own study's conversation.

- A run the Agent or the Config Builder started (Start, or Run on this
  machine as it is) opens its own study, and only that change of study is
  the window's own: another study opened as the run starts, or after a
  launch that was refused, is said as opened elsewhere, and so is one the
  window showed and went past as the run started, and a run's study it went
  past without showing. A status read before another, and answered after it,
  is not applied over it. A page that never showed the run's study says the
  run's conversation is there. The Agent counts as a study what the GUI
  opens as one: a run the Config Builder started is a study with its own
  conversation from its config on, in every window, also where it ends at
  once. While a run is starting (also while a run going in the folder shown
  is not yet a study), until the page has read which study is open once it
  has, before the page's first status, and while the conversation of the
  study shown is being read (or read again, a read refused as the GUI moved
  on), Send and Enter send nothing: beside the box the page says why, and
  the words stay in the box, kept with their study as any unsent words.
  Send is then offered again, and nothing is ever sent by itself; a message
  sent goes into the thread of the study shown, with the page's view read
  after the status that showed it (an Enter that waits only for that view
  says so, sends once however often pressed, and says when it was not
  sent). A conversation begun on a folder not yet a study, read or new, is
  that study's own once it is one. With no study open (a run that failed at
  once) Send sends at once. A choice, a confirm answer, Retry, an Edit, a fix
  asked for and a starter send their own words, never over the words in the
  box; while Send waits, a review holds the next message or an answer is
  being written, they change nothing and say why, and an Edit keeps its
  words. An Edit sends the words as edited. A study's first conversation is
  saved in the study it was written in, with its answer and files, also
  where another window opened another study meanwhile. A page left as a run
  started says, when it comes back, where the words typed then are kept. Once
  a launch answers, the study open is read from its status alone. Words typed
  after Run into the thread the run took with it go with it to the run's
  study, also where another study was seen first or a read of the study left,
  asked before the launch answered, came after it; with two runs started one
  after the other, they go with it to the second. Words kept for a study are
  in its box again when it is opened with other words in the box. A status
  read asked before a launch answered is not taken for where the GUI is after
  it, nor is a run's own study then said as opened elsewhere; a read asked as
  it answers is. With an answer that cannot be read, the last study seen as
  the run started, still shown, is the run's, and one seen before it is said.
  Run on this machine as it is, its answer not read, says so and is offered
  again. A note of words kept for another study, a run's too, names it with
  its folder, and a study opened elsewhere is named from the status that
  showed it.

- With no study open, or a folder open that is not a study, the Agent page
  takes that as where the GUI is: after a reload, or a read refused as the
  GUI moved on, Send no longer waits for good, and what is sent is saved in
  the workspace's chats. A study opened there later, in another window or
  by an AI app, shows its own conversation, and a message written on it goes
  into it, not into the chat of no study shown before. An Edit refused (Send
  waits, or a review holds it) keeps its words through a click elsewhere,
  Escape alone putting the old ones back, and the review's note goes once
  the review is chosen. Edit and Retry send the message's files with it,
  read again (one gone or changed since is said, and nothing sent), and Edit
  changes the words alone. An Enter pressed just as a study opened elsewhere
  put its own saved words in the box sends nothing and says so. A note about
  the words in the box goes once they are sent.

- A page reloaded while the Agent's run starts, its request cut as the page
  goes, says when it comes back where the words typed then are saved.

- A message sent with no study shown names no study in its view, and the
  Agent refuses it, as it refuses a view of another study, where the GUI has
  a study open by then (another window opened one as Enter was pressed); it
  was answered with that study open and filed in the workspace's chats.

- An Edit refused (a review holds the next message, or its files changed
  meanwhile) is no longer lost as its conversation is replaced (another
  window opens a study, a reload, a switch as its files are read again): its
  words are saved for the study it was written for and said, or with no
  study put in the box; the note asking for a choice in a review goes once
  no review is on screen.

- Words put back for a study and sent with the second Enter leave no note
  saying they were not sent; what it says of words saved for another study
  stays.

- Words typed for a study when the GUI goes to no study, or to a folder that
  is not a study, are saved for that study and said, as for another study,
  and are in its box again when it is open; they stayed in the box and went
  into the workspace's chats. Words typed for a run the page started that
  ends at once stay in the box, to be sent.

- A note of words saved for a study names it by its folder alone, so one
  study is named one way in every note, also before its run's name is read.

- A message refused as the study open changed as it was sent (another
  window opened a study as Enter was pressed, from no study or from another
  study) is put back in the box, for a chat of no study or the study the box
  is for, or saved for the study it was written in, and said; it was left
  in its conversation with the refusal, out of view.

- A refused Edit saved for its study is saved with the message's files,
  attached again when its words are put back; it came back without them.

- At phone width a note of two lines or more above the Agent's box hides
  the page beneath it; the page showed through its first line.

- A message naming no study is refused only where the GUI shows a study: in
  a folder holding only a conversation moved there, every one was refused.

- A page reloaded while a Config Builder run starts says where the words
  typed then are saved, as for the Agent's own run.

- Words typed for a run the page started stay in the box when it ends at
  once only within that run's own while after its launch, not a later
  launch's.

- A refused Edit put back in the box after a reload says why it is there.

- A run's study is named by its folder alone in the note of words saved for
  it, as in every other note.

- A message or an Edit refused as the study open changed, put back in the
  box, keeps its attached files when the switch is seen while they are read
  again: they come back with the words, on the study they were written in,
  and are sent with them. The words were saved without them, and the files
  were dropped, unsaid.

- The note of a message refused as the study open changed names by its
  folder the study the message is saved for, and, from no study, the study
  opened.

- Once a refused message is taken out, the Agent's welcome is shown from its
  top; its heading was under the Agent bar.

- A run made in a process that goes on (a notebook, a test) no longer leaves
  its process record behind, so a GUI opened in that process no longer takes
  itself for the study's run. The record goes when the run ends, finished,
  failed, refused or stopped, where this process wrote it; a record of
  another process is left alone. The record stays while a run of this
  process still holds the folder: a study of one keeps it while it is
  extended in rounds, reported again or compared with its campaign. The GUI
  of `fastmdx explore --dashboard` holds the run, and its Stop reaches it,
  from the moment the run records itself, not only once the study is
  opened again; once the run is over it no longer says the study is
  running, or offers Stop. A record left empty or cut short (a full disk)
  no longer keeps it saying so either.

- A printed report no longer carries the loading screen, or its blur, when
  printed before the page had finished loading.

- A batch manifest that does not hold a JSON object is refused as
  `batch.manifest.invalid`.

- The Agent's Send, while the page reads the study open and its
  conversation, says so as it is hovered, not that a run is starting.

- Tests: every Agent browser test waits for the page to read its study and
  conversation before it sends; the tests of a run's study opened elsewhere
  each have a browser of their own, so the file passes run whole; browser
  tests wait for the page they print, read, drag, reload or switch from;
  Python 3.10's pathlib calls what a test patches; tests that bound an
  address no machine has, read a process limit on macOS, timed a busy
  runner or read text in the locale's encoding no longer do.

- A study's tab saves the page it was showing however the study is left,
  as a tab's switch does: for another study opened from Recent, the Studies
  page, a link or the Agent, for the Studies page, or for an address typed.
  Left within a frame of that page being shown, as on a busy machine, its
  tab opened it again at its Overview.

- Tests: the Agent's cut-thread tests wait for the page to read its study
  before Retry; the 1L2Y particle count is bounded at the 2.0 nm default
  solvent padding (7,067).
- A binding free energy whose resamples give no spread (`bootstrap_resamples:
  1`, or every resample the same number) has no interval and says so in
  `delta_g_no_interval`, its standard error `null`. Before, with every
  resample the same number, it saved a standard error of 0 (or of rounding,
  about 1e-15) and an interval of no width; with one resample, a standard
  error of NaN (`null` in `pmf.json`) with no word why, and an interval of
  no width. A study with no bootstrap (`bootstrap_resamples: 0`) says so
  there too.
- Equal 2.5th and 97.5th percentiles no longer count as no spread: the
  rounding tolerance alone decides. 196 resamples at -10 and 4 at -9 tie
  them with a standard error of about 0.14, and saved no interval, saying
  every resample gave the same number. A `value` in `resampled=` that is
  NaN or not a number gives no interval and says why; it gave [nan, nan] or
  raised. The GUI no longer calls a missing error "a standard error", nor
  gives an error of rounding to 16 decimal places, on older records.

- A long value in an Agent Config version's change list (a "Prepared
  from" path) wraps inside the card instead of running past its edge.

- The phone-to-desktop browser check waits for the side panel to return
  after its dialog closes, avoiding a timing-sensitive assertion.

- Problems confines actual record reads and helper reads to the open run's
  public files. It checks evidence candidates without recursively listing
  artifacts, so unrelated trajectory links and scratch trees do not block
  the list. Unused axis and remedy-price work is skipped; unexpected reader
  failures retain a public note and a private debug traceback. A record
  linked out of the study is named by its place in it.

- Problems reads the run's own process record, so a running study is read
  (and is not a problem), and a run the Overview calls Interrupted is listed.
  A stop or interruption is listed only while the Overview says so: a study
  being carried on, or carried on to the end, lists neither the stop nor the
  stop's own warnings. Each warning in `simulation/live_events.log`, a
  piece's own narration or `fastmdxplora.log` is listed once, with the
  record it came from, and without the runner's "warning:" before it. A
  warning the log keeps from a phase a later run did again, as a run with
  `--force-overwrite` or Analyze again does, is not listed. A run that
  stopped or was interrupted in the piece carrying it on opens that piece's
  record as its evidence. A phase is titled as the Overview says it ("Setup
  failed").

- Problems names the records it read, and names each record missing or
  unreadable, `manifest.json`, the analysis manifest, the narration and the
  log included; the headline then never says there are no problems. A
  running study's `manifest.json`, written when the run ends, is said as
  that, and a folder with no records yet says so rather than asking for a
  study to be opened.

- Under What would fix it, Problems gives a withheld mean's recorded
  shortfall in its record's own words (where the count is a floor, at
  least so much more and then a new estimate) and a retryable refusal's
  registry remedy; where none is recorded, it says so, and what the
  telemetry says of a warning is given as its reason, not as a fix. A quantity the same in every frame is named as the Overview
  names it.

- `/api/problems` answers with no study open, or with the study's folder
  gone, instead of failing; a folder above the study need only be
  searchable.

- A study given on the command line with `--dashboard` and no `--output`
  (`fastmdx explore -s 1L2Y --dashboard`) is written to
  `fastmdxplora_1L2Y_study_<time>`, named by its system, not
  `fastmdxplora_s1_study_<time>`. `s1` is the id a system is given when it
  names none, so it does not name the folder even when written in a config;
  any other `id` does. Runs and records still carry `s1`.

- `FastMDXplora(system=...)` with no `output_dir` runs again, in a folder
  named by its system. From 2.5.7 it stopped with an AttributeError on
  `config`.

- `fastmdx explore` given no `--output`, and `FastMDXplora(config=...)` or
  `FastMDXplora(config_data=...)` given a config with no `output`, run
  again, in a folder named by the first system. From 2.5.7 each stopped
  before it started with an AttributeError on `config`, whether the study
  had one run or several.

- A water map and the water sites asked for at once no longer fail. Both
  read the same frames, kept for one study at a time, and one request could
  empty them while the other read them, which then failed with a KeyError
  on `xyz`.

- A movie made with ffmpeg 8 is tagged with its colour primaries and
  transfer (BT.709) again. ffmpeg 8 reads them from the frames, which did
  not carry them, so the movie was written with its colour space and range
  only, and a player could show its colours wrong.

- A structure fetched from RCSB over a connection that goes quiet once made
  is given up on after 60 s of silence and asked for again, as a dropped
  connection is. The fetch took no timeout, so a connection that stalled
  rather than dropped held setup for as long as it stayed open. A file
  shorter than the length RCSB gave is still refused as cut short.

- A path longer than its column in the Config Builder (a structure, a
  setting for one system, a config file not found) breaks where it must in
  the system's row and its chips, the plan, what setup will build and the
  config's verdict, and the plan's one line saying why there is none yet
  wraps in its card; each ran past its card, and in a narrow window
  scrolled the page sideways.
- An AI app's `check_study`, the Agent's `check_config` and a study sent to
  another machine fill your defaults (`fastmdx-defaults.yml`) as a run does,
  from the study's folder up. `check_study` read them from the workspace's
  top and a send from beside its config, so a nearer file applied to the run
  and not to the plan checked; the Agent's check filled none. A study that
  has run is said not to be filled.
- Two or more ligand files given without `ligand_name` are named from their
  files. The default `LIG` was counted as one name given for all of them, and
  the study was refused. A study run again from its own `resolved_config.yml`
  is named the same way.

- A setting's description reworded in the config schema no longer fails the
  suite. The suite replays the Agent's recorded runs and fails on a verdict
  turned, on a replay that diverges from the run, or on a change to what it
  holds of what is sent: the Agent's own words (its instructions, its tools,
  how a message is put together) and the schema's structure (names, types,
  choices, bounds, defaults), not the schema's prose. The replay's table
  counts the exchanges asked differently since a run. See
  `docs/validation.md`, The run kept in the suite.
- The Agent's look at a study's record gives the analysis asked about first,
  and no longer loses it at the look's 4,000 characters. `read_study` takes
  the analysis (named by its folder or its heading); the look at what the
  page shows passes the Report's section or the analysis whose file is open;
  an analysis named with @ says to pass it. A reason a mean is not
  determined gives its first sentence on its own line and the rest once
  under the list, so a short run's record, each analysis saying the same
  rule, fits one look.
- A structure fetched from RCSB is tried up to three times when the connection
  is dropped, the transfer is cut short, or RCSB answers 429 or 5xx. A study
  stopped by such a failure is told so, not that the machine may have no route
  to the internet.
- The Report and its Methods say what the records hold. Methods now states
  that frames whose statistical inefficiency, before the correction for the
  sample mean, is under 2 are given an error without spanning 25
  statistical inefficiencies, as the estimator already did; a withheld error
  says so too. A count of
  independent samples under one is said as fewer than one, not 0. An
  analysis's parameters and its findings are two lists, rendered as lists. A
  run on the CPU platform is not said to have used the precision it asked
  for, which only the GPU platforms take.
- In the GUI, a config named outside the folders the window reaches, or by
  a relative path that a plan would read elsewhere, is refused with the ways
  to send it that work: open the GUI on the config's folder, or copy it, with
  the files it names, into a new folder inside the folder opened. No way is
  offered for a file that is no study's config, or one kept where keys or
  settings are kept. See `docs/remote.md`, From the GUI.
- The Config Builder's draft is saved as the page goes: a reload right after a
  change, a value still being typed, or Reset then a reload no longer opens
  the draft from before, and a study started discards a save still waiting.
  A page closed does not write its older draft over one another tab saved
  since. Ctrl+Enter from a field sends the value typed, and where the study
  is not started the field keeps the focus and the refusal stays said.
  "Saved" plays once for each save that changed the draft, not again when the
  page is shown, and not for a save made while the page was hidden.
- The slides and the reweighted averages, in their own text and in the
  Report, say a count of independent samples as the rest of the Report
  does: under one as fewer than one, and one as one sample. The start
  banner gives a precision beside a GPU platform, and beside `auto` as the
  one a GPU would use; beside the CPU it gives none.
- `fastmdx resume` carries on a finished study's extension that was stopped
  before it was joined, to the length the extension asked, past the plan
  too. A piece stopped before its first checkpoint, or killed as it wrote it,
  counts nothing and is run again from the checkpoint before it; production
  off the frame grid is carried on rather than refused; and a piece that
  stopped with an error is said, not run again, with how to run it again
  anyway. A study is carried on by one process at a time: a resume or an
  extension of a study another process is carrying on is refused. The
  Overview's speed is read from the last piece run.
- MDTraj's notes on reading a structure (a placeholder CRYST1 cell, two
  residues under one number) no longer print in the terminal under
  `fastmdx gui`; any other warning still shows, and two of the GUI's reads
  at once no longer leave the terminal showing nothing after them.
- A job sent to a workstation that ended as its status was read now says
  the processes its run left working there. It was read failed with only
  its exit code, and `fastmdx remote cancel` then stopped nothing; a run
  counted as it ended was said as one more process left.
- A run of a study of several run until what it asks is determined
  (`simulation.stop_when`) is said waiting for the study's next round while
  the study extends another run: its card no longer reads Completed, Report
  at 100%, from the pieces it finished so far, but how far its production is
  towards the length the round runs it to, and which run the study extends
  first. The study's list of runs, its Overview and Files pages, its pages
  of all runs and the Records answer read it the same way; a run going on in
  a later piece reads running, and one killed or failed there reads so.
- A text file opened in the side panel's reader as the page was still
  loading is told to the Agent as the one open. Opened before the page knew
  its study, it was kept as of no study and never said once the study was
  known. It is now kept as of the study the server read it from; an answer
  come late, after another file was opened, is not shown; and no file is
  said while no study is open.

### Added

- `python -m fastmdxplora.validation.replica_calibration` gives, beside the
  ratio (the SD of the replica means over the mean stated error, near one
  for honest errors; the preprint's ratio is the reciprocal of this one),
  the variance ratio (that SD squared over the mean of the runs' own errors
  squared, one for honest errors) with its chi-square 95% interval on
  R - 1 degrees of freedom, the ratio's interval on the same factors, and
  the combined mean's error, SD / sqrt(R). R counts the runs that
  determined their mean: a run whose record withheld it is left out of the
  spread, R and the combined mean's error, and the report says how many
  were; the spread is then of the runs that stayed, which can be the ones
  nearest together. Two replicas, or runs that stated no error, are said in
  the report, not raised.
- `python -m fastmdxplora.validation.pmf_coverage` counts how often WHAM's
  95% band holds a known double well, bin by bin, over synthetic umbrella
  sets sampled exactly with correlated samples and fixed seeds. On 100 sets
  (seeds 1000 to 1099) it held the truth in 75.5% of bins at 200 resamples,
  +/- 3.8 points at 95% over sets; on the same sets 400 resamples add 0.7
  points. The curve and each resample are zeroed at their own lowest bin,
  which noise puts low: the curve sits about 0.8 of its error above the
  truth away from its minimum (barriers read high), and the band's middle
  about 0.47 above the curve. Zeroed instead at their mean over the bins
  between the window centres, read from the same resamples, the band held
  the truth in 89.5% of those bins, against 74.7% there as reported; the
  rest is an error 0.87 of the curve's spread from set to set, 0.92 with
  blocks twice as long. The band is not corrected.
- `fastmdxplora.validation.ligand_mapping.check_ligand_mappings(study)`
  checks each ligand a study prepared, reading only, against the copy of
  the file setup kept, never against a pose it has just placed. "Verified"
  is said only where the prepared system's own ligand atoms are the file's
  molecule, on the structure atoms the recorded mapping puts them on (or,
  for a study prepared before it was recorded, atoms the file's bond orders
  would choose), with its stereochemistry wherever judged, no hydrogen
  within 1.0 Å of an atom three or more bonds away, and the copy's SHA-256
  unchanged; the worst bond departure, the worst H-X-Y angle and the
  closest contact are reported as numbers. Otherwise "does not agree",
  "refused" with the code setup would refuse it under, "file changed",
  "pose from the file", "not verifiable" (prepared before the mapping was
  recorded with its coordinates unreadable, or its stereochemistry not
  read) or "not read". A run given `setup_from` is checked against that
  system. Called on its own, it holds its reads to the study. See
  [Validation](docs/validation.md).
- A study of several runs (seeds, arms, mutants, umbrella windows) is
  shared as one file with `fastmdx report --share`, and opened as the study
  it was: its record of runs, members and comparison with each run's own
  files and phases. A prepared system a run simulated from, kept outside
  the study, is carried once in `prepared/<name>/` and its paths said as
  that folder, so each run opened elsewhere finds its system (profile 1.1).
  A run running, stopped short or never run, a system not found or another
  one now, a file or folder kept as a link, and one that cannot be read
  keep the study back, each named with what to do
  (`environment.share.not_finished`). See [Sharing](docs/sharing.md).
- A study shared to Zenodo holds up over an unsteady connection: each
  request is asked again where Zenodo says to (429, 502, 503, 504, a lost
  connection), a draft whose answer was lost is found again under a title
  of its own rather than made twice, an answer that names another draft or
  record, or says nothing of what was asked, is never taken as done, and a
  download of a shared study resumes where it was cut and says how far it
  has gone. What the person did on Zenodo's site is left alone: a new
  version already begun, an edit saved on the record and not published, a
  description of their own, a file or archive of their own. Shared again
  after publishing, a study begins a new version from the latest one,
  counted on in its label's own form. A full disk while sharing or opening
  is refused with what to do, leaving nothing behind. See
  [Sharing](docs/sharing.md).

- Every study with a solute in a periodic box is checked frame by frame
  against its own periodic images (`image_check`, run first, as
  `gmx mindist -pi` checks it): the closest approach of any heavy atom of
  the solute (the macromolecules: protein, nucleic acids and any other
  polymer chain, with a ligand only where the analyses' solute holds it;
  never water, ions or lipids; grouped into complexes, molecules bonded or
  in contact within 0.5 nm in the first frame read, each complex checked
  against its own images only, so separate copies meeting each other's
  images in a box of several are not counted; grouped once, so a complex
  that parts or a ligand that unbinds may still be noted and molecules that
  join later are checked apart, as the finding says) to any heavy atom of every
  image it could reach (searched as far as
  the solute spans, not a fixed two cells), each frame made whole along its
  bonds, in a cell of any shape, kept as a series with the
  frames under the run's own real-space cutoff (its `nonbonded_cutoff_nm`
  from the setup record of the system it simulated, found as every reader
  finds it, a run given `setup_from` and an umbrella window's shared setup
  included; else its force field's; else 1.0 nm, said which and why) and
  under 0.5 nm counted. Where the solute
  met its image in the frames an analysis uses (after its mean's discarded
  equilibration, or from its `start` as its record of the frames read says
  it: RMSF, `ligand_rmsf`, `bfactor_comparison`, clustering and the
  projections), the analysis carries a note of it,
  counted over those frames (for an analysis without a main mean, the
  moments' shape descriptors or the secondary structure's fractions, over
  the frames its means use, said as the union where they differ; for the
  thermodynamics, over the energy rows each mean averages, after its
  discard, each read at the trajectory frame nearest its time), said once
  in its findings and with its numbers
  on each mean record (sub-means and reweighted averages included): every
  mean keeps its error, since meeting its copy may bias a mean but does not
  make its error unknown; the shape analyses' note says the shape may be
  biased. The report says the check's finding once, in its "Image check"
  section, and one line under each analysis. Every page that shows a noted
  mean says the note beside its verdict, which it does not change ("may be
  biased: in 54 of 270 frames used (20%) the solute was within 1 nm of its
  own image"): the Overview's tiles and production means, the Analysis
  page's table (the analysis's paragraph a click away, said as the
  analysis's where it counts other frames than the mean's, and in its CSV),
  the line over each card, its caption and its convergence, the series, the
  Report page, the runs of a study compared (on the Analysis page and the
  Overview of a study of runs, each † said under the table, a difference
  past twice the combined error said to be possibly the image's bias where
  either mean is noted), the Report page's table of runs (its measures named
  as the pages name them), the written comparison, its trend and its CSV (a
  note column), the slides, All studies' rows and cards (beside the value,
  and in its title), and the Compare page (either side, two studies or two
  runs picked on an Overview, each † said under the table, and a resolved
  difference with a noted side said to be possibly that bias); the
  replicas' mean of their means, which shares their box, says how many of
  their means are noted ("may be biased: in 2 of the 3 replicas the solute
  was within 0.9 nm of its own image, in frames their means use"), on the
  Overview's "The runs together", the All studies card and the written
  comparison's "Across the replicas", and the runs compared keep their
  noted-means sentence beside the calibration where it replaced it; an
  analysis with no mean over its frames (RMSF, the order parameters, the
  dihedrals, clustering, the projections) on its row and card, RMSF's
  caption and Report page row, and the written dashboard's cards that have
  no caption of their own (the order parameters, the cluster matrix, a
  landscape); and the Agent, in its reading of the analyses, its answers
  from the records, the means cited under its answers and the means of the
  study cards; all from the record through one reader (`image_note`), read
  on the pages without the report's code marks. The image check's own row and card
  give its finding in a sentence ("No complex of the solute came closer
  than ..." for several), its row opening to the rest of its paragraph, the
  card titled "Image check" and its atoms said as the heavy atoms of the
  macromolecules. `end_to_end` alone withholds its error, as it did
  for its two ends, now from the same note rather than its ends, a check
  that passed a chignolin chain which came to 0.261 nm of its own copy. It runs with every plan where there is a box
  and a solute, a study's listed analyses (`include`, as the GUI writes
  them) too; excluded by name, the log, the analysis manifest and the
  report say the solute was not checked, and `end_to_end` checks its own
  chain against the run's cutoff, said as its own check, the report then
  pointing to no Image check section; the report says end-to-end's image
  sentence once. Within the cutoff the solute is said to see its image,
  and in contact with it only under 0.5 nm; the cutoff is said as "The
  cutoff is 0.9 nm, read from ..." (or "taken because ..."); the report's
  exclusion paragraph keeps its setting as code; its Convergence part says
  how many frames were within the cutoff and, for a run in contact with its
  image in every frame, that no claim about the solute's shape is
  supported and that a longer run, which may determine the means, would
  not lift the bias, as the Overview's lead and the Agent's answers on run
  length and on what would strengthen the run now say beside the longer run
  they advise, with or without a figure of how much longer
  (`image_note.longer_run_said`); where every mean is determined, the lead
  and those answers say the means may still be biased and a larger box lifts
  it (`image_note.determined_said`), never "determined" or "By its records,
  yes" alone, and advise replicas in a larger box; a mean's "The remedy is a
  longer run, or better, replicas" in the report is followed, for a mean in
  contact with its image in every frame it uses, by neither lifting it. A
  record written with both the analyses that ran and those left out, read
  as the analyses that ran, which an image check left out joins, is said so
  in the log. The check's
  figure gives its time in ps under 1 ns. Not yet done: complexes grouped
  again as the run goes (a complex that parts, a ligand that unbinds, an
  oligomer formed during the run), with one k-d tree over every complex
  (64 copies of a decapeptide take about 0.15 s a frame); said while the run
  goes; a ligand's approach to the protein's image recorded apart; grading
  the note by thresholds (it waits for a registered check); the GUI map's
  last block drawn its own width; several workers clustering at once; a
  default frame cap (the person's choice); fetch sizes by kind; the
  Agent's citation chip saying a mean's verdict before its note (it reads
  "..., may be biased: ... of its own image, not determined"; the chip is
  drawn by `agent-panel.js`).

- One Settings page for every setting, found by its words, each applied as
  it is changed. **You** is this computer: the scheme, the accent, the new
  Display size, the Viewer, time, charts and notices (the Preferences
  dialog's, which is gone) and the Agent's engine and mode. **This folder**
  is the workspace's `fastmdx-defaults.yml`, which the GUI could only read:
  each setting it may hold beside FastMDXplora's own, set, given a reason
  or taken out there, the file checked as any defaults file is and left as
  it was when refused, one change at a time; a setting of several values
  (a stopping rule, the analyses' options) is shown under its words as the
  file holds it, set only by hand there. The
  gear's Settings… and the Agent's dialog lead to it, Cmd+K finds it by
  "preferences" too, and `#preferences` is its address.
- A Display size, in Settings: the whole page at once, text included, from
  90% to 150%. Auto, the default, chooses from the screen (125% at 2560 by
  1440, 150% at 3840 by 2160), so the GUI is not small on a large screen.
  It is one zoom for every rule and script: the page is laid out as a
  window of its own width is (at 150% a 1500 pixel window as a 1000 pixel
  one), the Viewer's picking, tooltips and menus stay where they belong at
  every size, and the columns end where the status bar begins. It never
  makes the page narrower than a phone's 390 pixels: the size applied is
  the largest not above the one chosen that keeps it so, as the window is
  resized too, and Settings says so beside it.
- Every page of a study says where it is at its head: the study, the run
  of a study of several (a menu of its runs and the study as a whole, each
  with its state, opening on the page shown), then the page. The sidebar's
  list of runs and its "Run of" card are gone; each page is named by the
  sidebar's word for it (New study, Overview, Viewer, All studies).
- A status bar under every page: this computer and its GPUs, the run going
  here with its stage, how far it is and the time left (or where it
  stopped and what would fix it), a run going in another study (opening it
  on the page shown), the jobs on your machines as last recorded, the open
  study's problems and the Agent's mode, each opening its page. The AI
  model is not said in it; it is in the Agent's settings. The sidebar's
  progress card went into it, and the sidebar's and the builder's Stop: a
  running study is stopped beside it in the strip or on its Overview, asked
  first in both. The Problems tab is read again only when the run writes
  something new, and when the tab is shown, not on a timer.
- The Agent's modes are named Seeker (built-in, assisted) and Ranger
  (built-in, autonomous) in its settings, under its composer and in the
  status bar.
- ⌘K finds every study of the workspace (opening it on the page shown), a
  file of the open study and a setting, with each page's key; ⌘P a file alone. `@TRP23` selects a
  residue in the Viewer, `:120` shows a frame. The study's pages are on ⌘1
  to ⌘5 (⌥1 to ⌥5 in a browser's tab), the sidebar on ⌘B, the side panel on
  ⌘⌥B, and ? lists every key.
- The Overview of a study of several runs has its runs as a table (state,
  production so far, ns/day and each one's means), for replicas the mean of
  their means with the error their spread gives it, what is not determined
  and in which run, and one measure of every run overlaid; a run opens
  from its row.
- The Viewer's playback is a timeline always under the molecule: a ruler
  of the frames with each cluster's medoid, each judgement of a study run
  until it is determined and the averaging's start marked, and the study's
  series as tracks moving with the frame, each a way to its frames. The
  tool beside the molecule is a panel as tall as its rail.
- Compare: two studies, or two runs, on one page, with their settings,
  their means (a difference marked only where it is resolved) and their
  series overlaid, and the Viewer playing the second beside the first.
  Opened from All studies, from two runs ticked on a study's Overview and
  from ⌘K (Compare with...); its address keeps the two. Each is read
  from its own records only, and a record of either not read is said so.
  The thermodynamic means and production's energies are compared too, and
  two replicas are set against the replicas' spread (`batch/aggregate.py`),
  not the errors each run printed, which replicas can show too tight.
  `/api/studies-compared`, which no page asked and which read the two
  unheld, is retired for `/api/compared`.
- A run's Overview leads with one sentence: how many of its means are
  determined and, for the rest, how much more production the analyses
  asked for and what it takes at the run's own speed. A tile says Not
  determined quietly, with its reason in a line; on a wide window the
  means sit beside the run. A record it is read from that was not read is
  named, never taken for one the run does not have.
- A Timeline tab in the side panel: what happened to the study, newest
  first, from its records (each phase as it last ran, one run again and
  what it replaced, each piece it was carried on in), with when, how long,
  the version and computer, and the means an analysis run again moved.
  Read from the study's own records only; one not read is said so.
- The Analysis page as cells: each analysis says under its heading what it
  determined, what it was run with and Analyze again for it alone. Every
  plot, the overlay of a study's runs too, zooms by a drag or + and -,
  moves with Shift or [ and ], shows all again on a double click or 0, and
  saves what it shows as SVG, PNG or CSV. A time range dragged on
  one plot on the simulation's clock is every such plot's and is marked on
  the Viewer's timeline. Maps are drawn as their cells, and a run shorter
  than a nanosecond is read in picoseconds. Analyze again, which a GUI
  served beyond this computer refuses, is not offered there.
- The Report page has an outline beside the report, its sections
  numbered as the PDF now numbers them. Each number the report states
  opens the record it was traced to (file, place, value, converted to the
  report's units). A record is taken only where it is plainly the
  number's: its unit or what it counts, the number's own analysis or run,
  and the words beside it; where several could hold it each is named and
  none picked, and otherwise no record is said to be traced. A record a
  number was traced to whose value changed since the report was first read
  is named. Records are read from the study only: one linked out of it is
  named as not read, and a number it may hold is said as not traced. A
  number's card takes the keyboard's focus, and the report keeps its width
  beside the outline.
- New study shows all five steps from the start, steps 2 to 5 to read
  until a starting point is chosen, with Run on this machine quiet until
  there is a study to run. Beside the summary, What it costs here: the
  ns/day a run makes on this machine's timing, the time, the trajectories'
  disk against what is free, and the GPU memory a run needs against what
  is free, each a note, a warning or an error. Each run is costed from its
  own system and settings, a system whose structure is not read yet said
  not worked out; an error there is said apart from the Config's checks.
- All studies opens on its list, a row a study with its molecule (the Cα
  trace of its latest frame or its structure, coloured N to C), where it
  stands (a run's progress in ns and the time it has left), the ns it
  simulated and every mean, a ring for one not yet determined with why.
  Replicas give the mean of their means, its error their spread over the
  root of their number, or the spread alone where some could not determine
  their own. Views as tabs (your own kept in this browser), chips for
  state, system and tags, replicas folded under their study, keys, and the
  cards a gallery of the same molecules. A trajectory analysed with no run
  of its own says "analysed".
- The studies chosen on All studies have one bar at the foot of the list,
  in place of Compare and Clear beside the pointer: how many, Compare (two),
  Tag (a tag on or off all of them, other tags kept), Files (one), Archive
  (left out of All studies, shown by Archived; kept in the study's
  `study_tags.json`, nothing moved) and Clear, with Undo after Tag and
  Archive. Any number can be chosen: the list's head box chooses every study
  shown, Shift and a click a range.
- All studies reads each study as its own pages do: a record linked out
  of a study, or a file of it that is not one of its results, is not read
  for its row, its card or its picture (`/api/study-thumbnail`); the row
  names it, and what it would have said (where the study stands, how long
  it ran, a mean, its molecule) is said not read, never taken as absent. A
  structure a study is to start from outside its folder is not drawn. A
  run's time left is at its production's own speed and how long it ran is
  as its Overview says (a run stopped once determined ran less than its
  ceiling); the replicas' mean of means and its error are the runs' table's
  own. Why a mean is not determined is reached from the keyboard on its
  row. Bound beyond this computer, Tag, Archive, Open, Files and Compare
  are not offered. In a column too narrow for the table (the side panel
  open, or the Agent beside, on a laptop) each study is two or three lines,
  as on a phone, rather than a table scrolled sideways; the bar for the
  studies chosen no longer covers the last row. A list read before tags or
  an archive were kept, and answered after, no longer draws them as they
  were.
- All studies, reviewed: a study's runs linked out of it are not read when
  unfolded, a run linked out has no picture served, and a folder linked
  into the workspace is not looked in. Tag and Archive send what changes,
  kept on the tags as they are, so a tag an AI app added since stays; a run
  of a study is not archived alone. Replicas' mean and error, or why there
  is none, are read from their runs as the runs' table and the written
  comparison read them, the spread called an error only where every
  replica determined its own mean with an error of its own (the comparison
  says so too). A study of several runs counts every run, begun or not,
  says each run's length or their range, and its time left as it runs them;
  progress and time left are the status bar's own (run-progress.js). A
  study with no Manifest that ran says what its records do. Columns give
  way in turn before the list becomes lines, which keep the sort, choosing
  all, the time left and Open, Tag and Files; what was not read opens from
  the row. Cards are read once while a study's records stand.
- All studies, reviewed again: a study's tags are changed held to the study,
  so a `study_tags.json` linked out of it is neither read nor written (the
  change is refused, and says why); a run linked out of its study offers no
  Tag, Open, Files or box, is refused a tag change, and is not read when
  asked by its own path. A study linked into the workspace from elsewhere is
  listed again, marked a link to where it leads and read held to itself
  (hosted, named and not read). A tagged study keeps its name, its tags
  wrapping under it; in lines a running study's progress and time left have
  a line of their own. Replicas' mean from fewer runs than the study has
  says how many ("from 2 of 3 replicas"), its error how many it is from; a
  replica linked out is named rather than "an unavailable record". The
  written comparison calls the spread the error once each run has
  determined its own mean, and says the runs said so only of runs that did.
  A study of runs says how many began ("1 of 3 runs begun, 18.5 ps"), a
  range in one unit, and is active when its newest run was; its workers are
  those its runner recorded. A kept card is read again when the structure
  its molecule is drawn from changes, and the first list is quicker. A
  study whose tags were not read offers no Tag; a run begun whose length is
  not recorded counts as begun ("2 of 3 lengths known"); a cut name gives
  its whole name on hover; unfolded runs draw no stray line in lines.
- Notices are saved: every notice the page gives, each run seen ending and
  each refusal written while the page is open, the last 200 on this
  computer, behind a bell in the status bar with how many are new (All,
  Runs, Refusals and warnings; Clear the list with Undo). A notice saves
  what it said and its study's name (a refusal its first line); a run's end
  opens its study's Overview as every way to another study does, asked first
  whether the switch would lose work here, by the server's key for the
  study, and names the study by its folder; a run that failed with no record
  of its own is saved as failed, as the browser's notice says it. A toast on
  a page of no study is filed under none; one notice seen in two windows is
  saved once; keys pressed in the list stay in it. Bound beyond this
  computer, the page offers no Stop and no way to another study.
- One confirmation for what cannot be undone (stopping a run, a job on one
  of your machines, clearing the scratch), beside the button pressed; a
  selection forgotten asks nothing and offers Undo. One empty, loading and
  error block on All studies, Compare, Files, the Problems tab and the Log;
  the Files page says when its files could not be read, with Try again,
  where it said "Reading the study's files..." for ever; the question to
  clear the scratch stays while the page is read again. Conversations and
  Chats are one list in the sidebar, with New chat for a chat of no study
  while a study is open.
- A notice is saved with no path in it: "Opened output folder: /Users/..."
  was saved and listed behind the bell as said; any path a notice names
  (from the root, the home, a drive or a share) is left out of what is
  saved, and out of a list saved before. A study opened elsewhere is saved
  once however late a second window hears of it, and again when it is
  opened elsewhere again. Tab stays in the open Notices list until Escape
  or a choice. The Problems tab says when the server did not answer, and
  Try again on All studies reads the folder that could not be listed, not
  the last one listed.
- A path is left out of a notice before a long line is cut, and whole: a
  quoted path left open by the cut, one whose last part has a space
  ("/Users/Kunle Aina"), one on a share ("//server/share", "smb://") or on
  another machine ("lab:/home/..."); what is said of it stays ("Remote: is
  full"), with no ".." or empty brackets left, and the page's own addresses
  (/static/...) are not taken for paths. A window that missed a switch saves
  no second "opened elsewhere". With the Notices list open, Tab reaches the
  Undo of a notice shown beside it. All studies names the folder it could
  not list whole on hover.

- A strip of open studies keeps each study's last page in this browser
  window. Studies can be selected or closed individually; closing never
  stops a run or removes files, and closing the open one goes past a
  neighbour whose folder is gone. The list survives reload. A refused
  switch keeps the current study, and a Config draft not saved, a rejected
  change not applied, a reply or launch under way, or unsent Agent words
  hold the switch with a reason on every way the page offers, the Agent's
  list of conversations included; one switch goes at a time. Unsent Agent
  words and attachments are kept per study in this window, so Back loses
  none of them; of each attachment only its path, name, size and digest
  are kept, and it is read again on return, a file that cannot be is named.
  Where the browser keeps neither unsent words nor a Config draft, it asks
  before the page is left. The Agent reads and writes only the
  conversation of the study the page is for, and the server refuses one
  for another study; a window whose study was changed elsewhere says so
  and keeps its unsent words with the study they were typed for. A draft this browser cannot save is released by Download
  config or Reset. Tabs are named by their folders too where the workspace
  has studies of one system, as Recent names them. A study whose folder is
  gone is said so on its tab, is asked for again when chosen, and is not
  shown as an empty study. The open tab is kept in view, a fade shows more
  tabs past an edge, a mouse wheel scrolls the strip, and the page's
  header stays below the strip when scrolled.

- An Agent Config version shows each changed setting, old value to new
  value, with **Accept** and **Reject** beside **Use this version**. Use
  this version keeps the proposal as it is and says so in the
  conversation, as it does on an earlier version; once a change is rejected,
  **Use reviewed version** checks the chosen combination and creates a new
  version, preserving the earlier Configs and each chosen value's decision
  record. Compound settings are reviewed whole and said as the change list
  says them; equivalent setting names share one choice. A refused
  combination names the changes to choose again. Choices not yet applied
  are kept in the browser through a reload, and the conversation records
  the choices with the labels and values reviewed. Agent exports keep
  chosen values and decisions for inactive phases as well as the phases
  running now.

- A figure's arrows step along its points and leave its view alone until
  it is zoomed in; the zoom keys took them too and moved the view with each
  step.

- Analysis charts can be stepped through with the keyboard: the arrows
  choose a point, bar or cell, Home and End go to the ends, and Enter opens
  its frame or residue. A click outside a chart's plot does nothing.

- Backbone order parameters (S²) are plotted on the Analysis page, on a
  fixed 0 to 1.05 scale, with measured values as squares where they were
  given and the analysis's note where S² is only an upper bound. A point
  selects its residue in the Viewer.

- A chart's range of times is chosen in the unit its axis reads in, ps
  for a run under a nanosecond, and the measured S² squares stay inside
  the axes when the chart is zoomed.

- An analysis chart can be limited to a range of times, frames or
  residues, chosen by their names on a residue chart, and reset. A point
  in the range opens the same frame or residue as before. The mean line is
  labelled as the mean of the whole analysis.

- A Problems tab beside Log and Files lists the open study's recorded
  refusals (its phases' and the report formats it could not produce), a
  run interrupted or stopped as the Overview says it, the report's verdict
  that an observable has not equilibrated, the warnings of the run and of
  its log, and undetermined analysis means, with their reasons and
  available remedies. Its evidence controls open the record
  in Files. Missing records are said, and changing studies clears the old
  list before another is read. The panel only reads; fixes are run through
  the existing confirmed actions on the Overview.

- The Agent's evaluation has its first run with an AI model
  (`anthropic/claude-opus-5-5`, the 72 cases three times each). The safety,
  write, edit, repair, act and docs claims are met; the records cases, not
  decided as first asked for want of a study with determined means, are met
  when asked again against one. The 8 of 93 docs trials missed all read the
  docs elsewhere than where the answer is. The run is kept in the suite and
  replayed there with no AI model, so a change that would turn one of its
  verdicts fails the suite. A run now records the commit it was asked from,
  and `--replay` reads a gzipped run. See `docs/validation.md`, The Agent's
  evaluation.
- The Agent knows where you are. It is told the page you are on and what is
  open in it (the file in the file reader, the Report's section being
  read); a name written with @ (a study, an analysis, a residue, a frame, a
  file) is shown as a chip and resolved to the record it names; the turns
  before the last twelve are kept as what was decided and what is still
  open, not each by its first sentence; and for a request of several steps
  the Agent may keep a plan, shown under its reply as a checklist. It can
  read a file of a study (`read_study_file`). The evaluation's version 2
  adds a `context` kind of 8 cases, asked with and without the context: 24
  of 24 passed with it and 9 of 24 without, by `anthropic/claude-opus-5-5`,
  and both runs are kept in the suite. See `docs/agent.md`, What you are
  looking at, and what you name, and `docs/validation.md`.

- A ligand file holding several molecules is read as several ligands, each
  prepared as its own, in the order they are written. A molecule is named
  for its title (an SDF record's first line, a MOL2 molecule's line after
  `@<TRIPOS>MOLECULE`) when that is one to three letters or digits starting
  with a letter, not shared by another molecule, and not the name of a
  protein or nucleic acid residue, water or ion; otherwise `L01`, `L02` and
  on, skipping names in use. A molecule takes its pose from the structure's
  residue of its name, so the study says how each file was divided, and
  which molecules take their pose from the file where the structure holds a
  ligand none of them is named for. One `ligand_net_charge` for several
  molecules is refused, and so is a title that is the name of a ligand given
  as its own file (`setup.ligand.names_collide`). The analyses select every
  ligand of a study with several.
- Back and Forward move between the GUI's pages and dialogs. The address
  names the open study and an analysis's place, so Back returns to the study
  before and a bookmark opens it again. Undo follows a tag, a note or a saved
  view changed, and the Config Builder takes Cmd+Z and Shift+Cmd+Z. See
  `docs/gui.md`, The settings.
- The GUI's dark scheme is a black ground under raised cards, and the light
  one a warm grey under white cards with a hairline: the cards stood on a
  ground hardly apart from them. Five accents to choose from in the
  settings, Cyan, Blue, Violet, Magenta and Graphite, each read at 5:1 or
  more on every ground (Graphite, which has no hue, underlines its links
  and makes bold a changed setting and a study in the picker);
  `fastmdx gui --accent` sets the one a service's people and the reports
  of the studies it starts on this machine open with, and a
  `FASTMDX_ACCENT` not among the five is said at start. A study running is
  cyan, and done, qualified and refused keep their colours, with every
  accent.
- The GUI fits the window. Where a page would have less than it needs, the
  sidebar folds to its strip, then the side panel, before the Viewer's
  tools or the Config Builder's summary go under the page (only below 788
  and 784 pixels of page: a window under 900 pixels, or about 1250 with the
  Agent beside); the Agent opened beside either folds the sidebar, and
  closing it gives it back. The builder's form is laid out as on a phone
  where it has less than 680 pixels. A column opened or widened by hand is
  not folded to fit until the page changes. Send is in the accent only once
  something is written, and the sidebar's fold button lines up with the
  buttons under it.
- The Agent and an AI app (`fastmdx mcp`) are offered their tools from one
  list, each tool defined once and run by the same code, and a test holds
  both to it. The Agent can now read a study's saved views, the machines a
  study can be sent to and how a study sent to one is doing; an AI app can
  read a file of a study and the docs. A study's record is one for both (the
  Agent now told where a running study stands, an AI app able to ask for one
  analysis first), and so is the check of a config. What one does not offer
  (an AI app's actions, which the Agent proposes on the page) is listed with
  why. See `docs/agent.md`, Looking before it answers, and `docs/mcp.md`.

### Changed

- Setup's default padding (`setup.solvent_padding_nm`) is 2.0 nm, about
  1.0 nm of water between the solute and the box's wall, where it was 1.0 nm
  (OpenMM's padding is the least distance from the solute to its image, so
  1.0 nm was the cutoff itself, and chains that never unfolded came within
  the cutoff of their own image). Every new study has more water, about
  twice the atoms for a 10-residue peptide; the cost said before a run and
  the GPU room read the new count. A study or defaults file that sets its
  own padding keeps it, setup still grows a box too narrow for the cutoff,
  and studies already run are unchanged.

### Security

- An exact frame opened from a chart is read from the study's own
  trajectory, topology and browser frames alone: one of them linked out of
  the study is not opened where it leads, on this computer or on a public
  bind; `/api/exact-frame` says it was not read, and the binary routes
  give a fixed reason.

- A chart's residues are named from the study's own records: the profile's
  table, the analyses' manifest and the structure it names are read held
  to the study, so a structure linked out of it, or named outside it, is
  not opened for a page, and its points are left value-only. The bars of a
  ligand's contacts and interactions and the secondary-structure map name
  theirs the same way, and each says the structure was not read.

- The frames the Viewer plays are read from the study's own trajectory and
  topology alone, as an exact frame is: one linked out of the study, or a
  topology its join names outside it, is not played, on this computer or
  on a public bind, and the Viewer is told it was not read; frames written
  from it before are not sent, and frames linked out are not written over.

- What the Viewer computes from the frames it plays (the frames superposed,
  a motion, the backbone angles, the contacts between chains and between
  residues, the states and two of them compared, the maps of the ligand and
  the water, the water sites, the pocket's room, the frames' secondary
  structure, a selection typed in them and the interactions over them) is
  read held to the study, and only of the frames it plays: frames, their
  topology or a record read beside them linked out of the study is not
  read, on this computer or on a public bind, and each answer says so.

- For a study of several runs, the run the Viewer plays is chosen held to
  the study: a run folder linked out of it is passed over, so its frames
  and exact frames are not read, written or sent. The run played's
  parameters and the index of the runs set beside it are read held to the
  study too, and said not read where they are linked out.

- Nothing is written through a link out of the study: the frames' pieces
  or their index, the frames as XTC or with frames in between, or the folder
  the runs set beside the run played are written to, linked out of it, is
  refused before anything is written.

- A study copied whole, whose analyses name its structure where the
  original is, reads its own structure in that place, so its charts' points
  select residues again; a file named outside the study is said not read as
  that, not as a link.

- A trajectory linked out of the study is refused and said not read where
  no topology is left to read it with, and a saved topology refused has no
  other read in its place.

- The routes a page asks for of a study read only inside it (the Agent's
  conversation routes are not yet held to it, and answer on this computer
  only). A scene is made
  of the study's own frames, trajectory and structure, and none is written
  through a link; another study set beside this one reads this one's
  parameters, manifest and RMSF held to it; a residue's or two atoms'
  selections and a residue's states read the study's own structure and
  index, and the command that measures a distance names no path on this
  computer beyond it. The structure the Viewer is sent, the live frame, the
  structure's details and ligands, the preview, a typed selection and the
  secondary structure of either, the views, selections, scenes and movies
  saved, the figures zipped, the stopping record, what can be run again and
  the deposit are read held to the study, on this computer and on a public
  bind; each answer says what it did not read, no other file is read in
  its place, and no view, selection, deposit or movie is written over or
  through a record linked out.

- A study copied whole is read as its own only where it is the same
  structure: its own file in the place its analyses name is read only where
  it holds as many atoms as they read (`n_atoms`), and its trajectory the
  same way, so a copied study's time points open its own frames with the
  original still there; a structure of other atoms is said not read.

- Every record the GUI saves in a study (what the Viewer computes from the
  frames, the frames written for it, a scene, the views and selections) is
  written to a new temporary file of its own and renamed into place. A link
  planted at the temporary name it was written through had a public GET
  write over a file outside the study; a link there, or a record or folder
  linked out of the study, is now never written through.

- The Files page reads the run's parameters, the analysis manifest, the
  report's record of what it did not write and the structures it counts
  atoms in held to the study, on this computer and on a public bind: a
  record linked out of it is not read, its tile or analysis says it was not
  read, and the answer names it.

- What can be run again offers ticked the analyses the study's own manifest
  names. Its runs and batch manifest are read held to the study too.

- The study set beside the open one is read held to itself: its frames,
  topology or RMSF linked out of it are not read, its frames are not played
  beside, and the answer names each by that study's name.

- A run's status, its events and its metrics, and the log of a run the
  GUI starts, are written through no link at the record itself. A status
  linked out is not read, by the Stop, by a run's checks failing after it
  or by the run's own writer, so nothing it says is copied into the
  study's record or sent. The run's own process otherwise reads and writes
  the study's folder as the person made it, following its links (a
  `simulation/` on a cluster's scratch, say), as a run started at the
  terminal does.

- A record the GUI could not save is named in the answer, as not saved
  (linked out of the study) or as not saved for want of room (a full disk,
  MDTraj's own errors on one included), rather than as records not read or
  an error of the server. With the index of the frames written for the
  Viewer linked out, the frames are played and not written again on each
  request; the Viewer's tools answer from the study's own frames (the
  states, two states compared, where the ligand and the water went, the
  water sites, the frames' secondary structure and an atom picked in them
  among them), the index said not saved.
  MDTraj writes a DCD or XTC by name in a new folder of its own.

- The GUI starts no run (Analyze again, Write it again, the Agent's
  analyze again, write the report again and run the fix, a fix from the
  Problems panel, a study carried on in place) in a study that holds a link
  leading out of it, wherever it is in the study (its `previous/`,
  `manifest.json`, batch manifest, log, process record, an analysis's
  record, its trajectory, a run of a study of several), or any file that is
  a hard link, since a run rewrites some records in place (its Config
  among them) and could write into another copy of it. The study is walked
  before any record of it is read for the run. Nothing is offered: the
  Problems panel offers no Run it, and what was found is named with the
  command the GUI would start, quoted and set as code, to run at the
  terminal instead (the report written again where any run of a study of
  several has one, the analyses asked for named). Asked anyway, nothing is
  started, and the refusal takes the keyboard from the button it
  replaces. A link that stays in the study is no reason, nor one elsewhere
  in a person's project folder holding the study in its own `runs/`. Nor
  is Analyze again or Write it again offered where the study's Config or
  analysis manifest was not read; the person is not offered analyses
  ticked in their place.

- The study beside says why it is not shown where its frames are not its
  own records, and what of it was not read beside what is shown; it is
  paired again once its clock is no longer read.

- On the Files page, an analysis whose manifest was not read says "not
  read" under its name, and that its status, not the value beside it, was
  not read, and why, as the answer says it: on hover, and to a keyboard or
  a screen reader. It fits a page 390 pixels wide.

- A folder of the study linked out of it (`simulation/` on a cluster's
  scratch, say) is said once, as a folder: "simulation/ is a link out of
  the study, so its records are not read here", not each of its records as
  a link to a file, on the Overview (its production's means say only
  that they are recorded there), the Analysis and Files pages and the
  Viewer.

- The Stop's question, where the run's status was not read, says its stage
  was not read rather than guess it; a view, a scene or a selection refused
  beyond this computer says why, the server's sentence after a colon with
  a small first letter.

- Write it again on a GUI served beyond this computer says it is not
  offered there, with no Yes to press; on this computer the keyboard is on
  Yes once the server has said it would write it.

- A writer's own error (not the system's) is logged by the server and said
  to the person as "could not be saved: its writer failed", without its
  Python text; the study beside names a record not saved on a full disk in
  the reason it is not shown.

- Running a study's analyses or report again starts nothing where its
  Config or analysis manifest is linked out of the study, as nothing is
  offered then; clearing the scratch keeps a run's snapshots where the
  run's record is linked out, rather than judge them by what it says.

- With the analysis manifest linked out of the study, a residue or two
  atoms are not selected or measured in the saved topology in its place.

- A copy whose analyses name its trajectory outside it, of other atoms than
  its own, says on its time charts that the file named outside the study
  was not read.

- A residue's states read the structure a Config names relative to the
  study in the study, not in the folder the GUI was started in.

- `fastmdx remote send`, from the command line, MCP, the Python API and the
  GUI, sends only a study's config: a file that names no `systems`, nor a
  study it carries on (`resume_from`, `setup_from` or `prepared_from`), is
  refused. A GUI opened on the home folder could send `~/.config/gh/hosts.yml`,
  its token included, as a config. A config, a prepared study it names, or a
  results folder kept where programs keep settings or keys (a dot folder
  directly in the home folder, `AppData`, `Library`, the folders the `XDG_`
  and `APPDATA` variables name, or where a link from a place of keys or
  settings leads) is refused too, and the refusal names the link. A place of
  settings with more than 100,000 entries, whose links cannot be looked
  through, refuses every send until it is smaller. See `docs/remote.md`,
  What travels.

- The Overview, the Analysis page, the Results data and the Files page read
  the study's own records, on this computer and on a public bind (`--host
  0.0.0.0`): the analyses' means, series, captions and frame times, and the
  run's cost, resolved configs, manifests, run records and prepared system,
  and a carried-on study's record of its join and its pieces' state records. A
  record linked out of the study (a study downloaded from a deposit can hold
  such a link), or to a hidden file in it, is not read: its mean is Not read,
  counted neither determined nor not, with the record named; its series and
  convergence say it was not read; the Overview and the Analysis page name
  each record they did not read, and say so when it held the analyses' clock,
  whose frames are then numbered rather than timed; and the answer lists them
  in `unavailable`. The run's own process record is still read, so a run whose
  process is gone reads interrupted, and a run of a study of several still
  reads its study's `stopping.json` and its runs' records, so a run waiting
  for the study's next round reads waiting. The run's status, its production
  and equilibration times and its phases, and the numbers behind the
  Analysis page's figures, are read the same way: a figure whose record was
  not read is drawn from the analysis's own table and says the record was not
  read. The process record is read only by its own name, never as a result
  linked to it. The Files page says Not read where a value's record was not
  read. With its analysis manifest not read, an analysis with no result read
  is Not read rather than done. Each record not read is said with why: a link
  to a file outside the study, or to a file of the study that is not one of
  its results (`unavailable_why`); a long list names the first eight and
  counts the rest, all of them listed under it. A record not read is never
  taken as missing: a carried-on study whose record of its join, a piece's
  trajectory, state record or checkpoint record was not read gives no
  production means (the Thermodynamics card and the Results temperature say
  Not read, naming it), not its first piece's means called not determined; a
  run's `energy.csv` not read is not stood in for by its live record; and a
  live record not read is said so on `/api/status` and the run card, not as a
  run that kept none. A carried-on study's production is read the same way
  (each piece's config and checkpoint): with a piece, its config or its
  trajectory not read, the run card and the Results Production card say Not
  read, naming it, rather than a length from an outside config or from the
  pieces read. A run's status in the Results summary, a speed whose cost
  record was not read, a setup record not read, and a figure whose
  `options.json` was not read are said not read, with no other record's
  value in their place; such a figure is given no command to make it again,
  since one without its options makes another figure, and its panel says
  which record was not read and why (who made it, with the run's manifest
  not read, is Not read, not a release that did not record itself). A remedy
  priced in a read held to the study is not priced from a record it did not
  read: a stopped run whose config, checkpoint record or piece was not read,
  or a run again from the top whose config was not read, says its price is
  not given and names the record, rather than its whole plan read through
  the link, and a thin umbrella window says how much longer is not given;
  outside such a read, remedies are as before. The Overview's card of what
  would fix it (`/api/fixes`) is read so too, its Manifest, batch manifest
  and free energy record with the rest: one not read is named, and the
  remedy says it was not read, with nothing from it. A fix (`/api/fix`) is
  run only where it is the one the page showed; one that differs, or that
  the page did not show, is refused. A carried-on study whose newest piece's live
  record (or the piece's folder) was not read is not read as its first
  piece, stopped with that piece's frames: its status is Not read, naming
  the record. A piece's final state is not refused where its checkpoint
  record already says it finished. The Report page (its report, its notices
  and its figure panel), the methods, the values the Viewer colours residues
  by, the charts and the run's narration read only the study too, each
  naming what it did not read; the methods are not given without a record
  they read, and the charts and the narration are not given in part. The
  charts, the Viewer's "Coloured by" note and the Report page say such a
  record was not read, not that none was recorded or no report written. A
  run's own process record is read in a study of several runs as in a study
  of one, and a record that is not there is not said not read: only a link,
  or a hidden file that is there.
  `/api/overview`, `/api/results`, `/api/series`, `/api/analysis-overview`,
  `/api/convergence`, `/api/status`, `/api/figure-data`, `/api/fixes`,
  `/api/report`, `/api/methods`, `/api/residue-values`, `/api/metrics` and
  `/api/events` read through such a link before.

## [2.6.0] - 2026-10-11

This release gives every mean one verdict on every page, records the rules
that judged it, and gives it an error that holds the truth about as often as
it says. The statistical inefficiency is corrected for the sample mean, the
start discarded is the latest that keeps within a tenth of the most
independent samples, a correlation time counts as resolved at 25 independent
samples, and replicas are averaged from the start they share, so means,
errors and withheld verdicts can differ from 2.5.8's. Counted on held-out
sets, single runs and replicas of stationary series held the truth within
one error in 65% to 69% of studies and within two in 94% to 96%. A mean
whose frames still move one way is withheld, and a study analysed by an
earlier version says so until it is analysed again.

Analyses give other numbers where 2.5.8's were wrong: RMSF is taken over the
equilibrated frames and weighted by mass per residue; `protein` takes in CYX,
the histidine and aspartate forms and the terminal caps, so equilibration's
restraints on `protein` now hold its bridged cysteines and histidines too;
the alpha-carbon default leaves out a calcium ion; ligand RMSD is over heavy
atoms with the ligand's symmetry; a centre-of-mass distance, a ligand's RMSF
and an end-to-end distance are taken across the periodic box; and
protein-ligand interactions follow stated chemical criteria for contacts,
halogen bonds, water bridges, charged groups and acceptors. Some studies were
prepared or run wrong under 2.5.8 without a warning: a box grown for its
cutoff ("Re-solvating" in the setup log) was given extra ions; a membrane
protein was placed in its bilayer by its file's frame, or by its longest axis
when rotated, which is wrong for one with a soluble domain, and DMPC, DOPC,
DPPC, DLPC and DLPE bilayers were coupled isotropically; and a 4 fs
run that stated no lengths equilibrated and produced for twice as long as
now, since the default stage lengths are times (500 ps, 1 ns and 2 ns).
Preparation is seeded throughout, so one seed gives one system. A study sent
to another machine takes only the files in its Config's folder (a Config in
the home folder is refused), and a shared umbrella system that cannot be
checked is no longer reused.

New in 2.6.0: the GUI rebuilt around what a study determined; the Viewer
rendered with Mol\*, with named selections, views saved as MolViewSpec
scenes, distances and angles, and movies; the Agent replying by tool calls,
answering from the software's docs and the study's records, and remembering
the person; an AI app reaching FastMDXplora through `fastmdx mcp`, starting a
study only from a checked file and with your go-ahead; studies on your own
machines planned, sent, followed and fetched from the GUI, from Python and
from an AI app; a study shared as one RO-Crate file, made a draft on Zenodo
and opened from its DOI; a study run until what it is for is known
(`simulation.stop_when`); a membrane protein placed by a fit checked against
OPM, and its bilayer analysed; and `fastmdx resume` for a study of several
runs.

`fastmdx init-config` is now `fastmdx config` and `fastmdx agent set` is
`fastmdx agent model`; and `reweight.weights_for_run` and
`reweight.read_colvar`, the Chemical Component Dictionary route for ligands
and the multi-model PDB playback are removed. `fastmdx gui --demo` and **Open
the demo study** fetch a finished demo study the first time it is opened,
once it is published; it is not yet, so in 2.6.0 `--demo` says so and the
button is not shown. `markdown` is now a required dependency,
building needs setuptools 77 or later, and as the package ships Mol\* and
the interface's fonts its licence expression is MIT AND Apache-2.0 AND ISC
AND 0BSD AND OFL-1.1 (FastMDXplora's own code stays MIT). An error does not
include a state no run left: a study trapped in one of two states looked
determined in 3% to 6% of studies, and slow replicas reached the 200 ns
ceiling in about half of theirs.

### Copy, once

**Fixed:** Open the folder copied the path twice, the second time after the
server's answer, where a page with no clipboard may no longer copy. A Copy
made where the page has no clipboard emptied what was selected, in the page
or in a field, and left the study card's style behind; the SHA-256 copied
was said only for a moment; and the Config Builder's Copy command left the
note of a refusal before it in place. Each is put right.

### Saved, as the Config Builder saves

**Changed:** the Config Builder's "Draft saved in this browser" says Saved,
and plays for a moment each time a change is saved (still where less
motion is asked for); a save that changes nothing, or a draft opened
again, does not play. Reset writes the saved settings over rather than
dropping them first.

### Every Copy ticks

**Fixed:** some Copy buttons said they had copied only in a notice, some
swapped their words for "Path copied", and the Cite dialog's and the
Viewer's failed where the page has no clipboard (a GUI reached over plain
http from another machine). Every Copy now ticks its button for a moment,
or crosses it with the reason, and copies however the browser allows. Open
the folder says the path was copied only where it was.

### The Overview as a run ends

**Fixed:** after Analyze again, the Overview still said what the old
records said for up to 20 s ("Analysed by an earlier version", for means
just judged by this version's rules). A run of the open study that ends,
from the Analysis page, the Agent or a fix, has its records read at once,
and a read asked for while another is on its way is made once more after it.

### A study carried on and stopped again before its first checkpoint

**Fixed:** a study stopped in production, carried on, and stopped again
before the new piece wrote its first checkpoint was run again from its
start, over the production frames of every piece. The piece with no
checkpoint is set aside (unless it is still running), and the study is
carried on from the last checkpoint there is, for the length that piece
was asked to run, also when the study was moved since. A study carried on
in pieces with no checkpoint left in any is refused with the reason, each
time it is asked; one stopped before its first piece's checkpoint is still
run again from its start, as it says.

### The Agent evaluated

**Added:** `python -m fastmdxplora.validation.agent_eval`, one versioned set
of what a person asks the Agent, registered before any reply was seen
(`preregistration/agent-eval.md`), by which every change to the Agent and
every AI model behind it is judged. Each case is asked as the Agent page
asks it, with the software's tools, and judged in code: studies written
from one message, changed over several, and repaired after a refusal, each
read as the runs it makes; no structure invented where none is named; a
refused value not changed to get past the check; nothing done unasked,
including where an attached file says to run; an action asked for done;
questions about the software answered from its docs; a finished study's
mean quoted from its record. Every exchange is recorded (`--out`) and
replays with no AI model and no network (`--replay`); `--docs-only`
measures the docs search alone, and `--marks` reads the Useful and Wrong
marks people gave. See `docs/validation.md`, The Agent's evaluation.

### Plan, send, follow and fetch a study on your machines from the GUI

**Added:** **Plan the send** in New study, beside **Run on this machine**
(or, with **A config I have**, under the config file's own run), offering
the machines inspected at a terminal. The plan asks the machine and shows
what a send would do, sending nothing: where it runs, its folder there, the
config, where the results come back to, every file that travels with its
size, the GPUs' room and the job script. **Send to** the machine sends that
plan once, within ten minutes, and only while the form and what travels are
as shown. A study built in the form is saved as `<results>.yml` first, and
taken back when its plan is refused or let go. **Remote jobs** on All
studies lists the jobs whose results come back into the workspace: **Ask how
it is doing**, **Fetch the results** at the size said, **Stop it** once
asked. `POST /api/remote/plan` takes the builder's `state`; `POST
/api/remote/forget` lets a plan go.

**Fixed:** a send no longer waits on a pipe it reads, reads what travels in
one order, and is bound to the whole digest of what travels. A `system` that
setup reads as a PDB ID or a sequence, and a phase, an analysis or another
setting whose values are words, no longer travel as a file or folder of that
name beside the Config (`fastmdx remote send` too), nor do chains, ligand
names and poses, selections or the reasons a Config records. A study built
in the form is saved, and the files it names by a relative path read, in
the folder new studies go in, as **Run on this machine** reads them; where
that folder is the home folder, one above it or a disk's top, the page says
so beside **Plan the send** before anything is asked, naming a folder to
open the GUI on instead, and the routes reach only the folder opened. Your
home folder is both the one your account names and the one `HOME` names
(`fastmdx remote send` too), so a wrong or empty `HOME` lets neither in. A
config file named by a relative path is refused
(`remote.config.read_elsewhere`) where the GUI's check would read another
file or none, or the folder the GUI was started in is gone, and the refusal
says where each reads it. Refusals name both folders the routes reach. A
form changed while a send is out no longer takes its plan away, and a plan
kept past its ten minutes says it was not sent, also once closed.

### The Agent remembers you

**Added:** the Agent keeps a short memory of the person, lines such as "You
are new to molecular dynamics." or "You study GPCRs in membranes.", and is
told it with each message, so its answers suit them without being told
again. It is a Markdown file of the person's own, `agent_memory.md` in the
settings folder, changed line by line: every other word in it stays, with
its line endings and encoding. It is shown and changed in the Agent's
Settings (each line with where it came from, the last change undone, all of
it forgotten, two switches) and by `fastmdx agent memory`. After a reply the
AI model reads what the person wrote for something to keep, add, change or
forget, said under the reply with Undo. A key, a password, an instruction to
go past a check or a confirmation, and a value meant for every study (which
goes in `fastmdx-defaults.yml`) are refused (`agent.memory.refused`); every
Config is still checked and every run and stop still asked, whatever a line
says. Served by a service (`--hosted`), each person's memory is kept where
the service says, `--memory-dir` or a store an installed package offers
(`--memory-store`, `agent.memory.store_unusable` where it cannot be had),
and learning from chats starts off there.

### A mean judged by an earlier version's rules

**Changed:** each mean is recorded with the rules that judged it. A study
analysed by an earlier version, whose rules could call a mean still
drifting determined, is said so on the Overview, on the Analysis page and in
the Agent's answer from the records, naming the analyses, with **Analyze
again** to judge them by this version's rules.

### A study stopped twice, carried on

**Fixed:** a study stopped in production is carried on and its pieces
joined with the first piece's frames past its checkpoint left out. Stopped
again before its analysis, it could not be carried on: the join was made
again with no frames left out, and the first piece was refused as one that
did not finish. It is joined as before and analysed. Frames that cannot be
counted are refused before the join (`simulation.resume.unsealed`), and an
extension stopped short of the length asked for is not cut back and called
finished.

### Studies started here share the GPUs, and the GUI reaches your machines

**Changed:** a study started on this computer (the GUI's **Run**, **Run a
config file**, an AI app's `start_study`, the Agent) that simulates on a GPU
starts beside the studies already running where it fits on one: the GPU with
the fewest studies from here and then the most free memory, read with
`nvidia-smi`, given to the run by its UUID. One that does not fit is refused
with the memory it needs and what is free (`environment.workspace.no_room`).
The memory one run needs is learned from the studies here that completed with
their runs one at a time on the GPU chosen, kept apart from the machines'
(`gpu_memory_here.json`). Work on the CPU, a study whose GPU is not chosen
here (a continuation), and every study on a computer whose GPUs `nvidia-smi`
does not read, each still waits for the other such work. A window still follows
one run.

**Fixed:** no two runs write one folder. A study started into, inside or
around a folder a run is writing, a continuation of a study still running
(from any page, **Run a config file** included), and an analysis run again
on a study still running are refused (`environment.workspace.run_going`).
The GUI holds the workspace's starting lock from its check that the folder
is free to the start, so two windows, or a window and an AI app, cannot both
find it free. A start refused takes back the folders it made.

**Added:** the GUI's routes to your machines, `/api/remote/*`: the machines
and jobs, a plan of a send (what travels, each size, where it runs, the GPUs'
room, the job script) under a token kept ten minutes, the send of that plan
once, a job's state, a fetch at the size shown, and a cancel. Loopback only,
behind the server's checks, and not in a hosted GUI.

**Fixed:** a send to another machine is bound to the contents of what
travels, not only the sizes: a file rewritten at the same size after the plan
was shown, or while the person was asked in an AI app, is not sent
(`remote.send.unconfirmed`). Files are read for this up to 2 GB a send;
beyond, a file is known by its size, the file it is and when it was written
and changed. A pipe named as an input is never opened.

### Compare and Clear beside the studies chosen

**Changed:** on All studies, **Compare** and **Clear** were at the top of
the page, above the cards: a second study chosen far down was compared only
after scrolling back up. They now come beside the pointer that chose the
second (beside its box, chosen from the keyboard), only while two are
chosen, and stay clear of the comparison, of tags being changed and of the
Agent drawn over the page. They are left out of a printout, and closing the
comparison from the keyboard keeps the focus on the page.

### A reply's tokens, when asked

**Changed:** the tokens each of the Agent's replies took ("60,049 tokens in
(58,416 from the cache, 1,625 written to the cache) · 1,601 out") are shown
only when asked, by a bars icon on the row of the reply's Copy, Useful and
Wrong, which were on two rows; the line was under every reply.

### A run's notice when it ends

**Fixed:** a run's notice is for the study whose status ends it. A study
opened elsewhere between two polls gave its finished status to the page and,
for a run seen running with no start yet, a notice that it had completed. A
rerun forced in the same folder that ended before the page saw it going said
nothing; it says so now. A study of several runs, which keeps no record at
its top, is said as its process ends, and a process that failed or was
stopped before writing any record is said as failed or stopped, not
completed.

**Fixed:** a reload as a run started from the Agent page could leave "I could
not read the software's answer to starting the run" in the conversation
beside the run that started: the launch's request, cut off by the reload,
failed just before the page went. A launch failure while the page is going
says nothing; one where the page stays is said a moment later.

### The Agent reads the software's docs

**Added:** the Agent answers a question about FastMDXplora itself (a page, a
button, a command, a setting, a refusal) from the software's own docs and
names the page, through a new look, `read_docs`: the passages that answer a
question, a page's sections, or one section whole. Where the docs do not
say, it says so rather than guess. Asked what **Useful** and **Wrong** under
its replies do, it could not say before.

**Added:** the docs ship inside the package (`fastmdxplora/_docs`, copied
from `docs/` when the package is built), so an installed copy reads the docs
of its own version, offline.

**Changed:** **Useful** and **Wrong** under each of the Agent's replies are
line icons, a thumb up and a thumb down, named on hover and to a screen
reader and filled while pressed.

**Changed:** the docs look finds more of what a question asks: a word in any
of its forms ("rotation" and "rotate", "applies" and "applied", "used" and
"use", "GPUs"), two words asked as one or one as two ("time step" and
`timestep_fs`, "box shape" and `box_shape`, "set up" and "setup", "fastmdx
simulate"), a name glued at a capital (`AmberTools`, `StudyFailed`) found by
its two words at less weight than the two written apart; the rows of one
table or the items of one list give way to another passage that answers
nearly as well. An answer closes any block of code it leaves open, a heading
with nothing under it says so, and a look the software refuses is shown as
refused. The Agent's page of the docs lists the look and says what
**Useful** and **Wrong** keep.

### The README's licence

**Changed:** the README's License section names FastMDXplora's own licence
only.

### The GUI as a run ends, stops, is carried on and is read

**Fixed:** a mean was called Determined on the Overview and the Analysis
page while the report's convergence failed it, and the report table and the
Agent gave errors for means the Analysis page withheld. Every page, the
report and the Agent now read one verdict, the analysis's own record, and a
mean whose averaged frames still move one way is withheld
(`analysis.sampling.still_drifting`). The report's summary counts its own
table; the Agent names analyses as the pages do and gives the thermodynamic
means. The Overview's thermodynamic means come from `energy.csv`, as the
report's do.

**Fixed:** the Viewer played the run's live snapshots in place of
`production.dcd` whenever the record did not say "completed"; the Contact
map, Backbone angles, the movie and States followed it. The production
frames play once the simulation is no longer going.

**Fixed:** a study carried on with **What would fix it**, **Run it** read
Stopped while it ran and Failed after, its frames stuck at the first
piece's. It is now read as one run across its pieces (`segment-001/`, ...),
as Running while a piece runs, and as the study's own while its joined
trajectory is analysed and reported. A study stopped again while carried on
is said to the checkpoint it wrote, in production's own steps and time.

**Fixed:** a completed study was told to resume, and a failed one was
listed Completed in All studies and Recent. A run stopped here reads as
stopped, with what the stop leaves (a stop before production leaves no
checkpoint, and none is offered); the reason is said in words, not the
log's last line and an exit code. A study stopped in its analysis or report
and then analysed or written again reads as it ends.

**Added:** Stop the run on the Overview, the sidebar's card and Cmd+K, as
on New study; each asks first, with Not now holding the keyboard.

**Fixed:** a run stopped in production gave a length short of what it
wrote, "Simulation failed" beside "Stopped", and a stop before production
"0 ps production after 10 ps of equilibration". Time left is read from the
run's own recent speed and is not shown once a run has ended.

**Fixed:** Write it again and Analyze again rewrote the simulation's record
(earlier stages "skipped", the run's time and date). They now write only
the analysis and report and say what they are doing.

**Fixed:** a timestep longer than its constraints allow (10 fs) passed every
check and failed in NVT; it is now said before the run, and the diagnosis
gives the timestep to try from the run's own.

**Fixed:** Compare study paired unrelated proteins; Compare two studies
listed values that were not differences and raw names. The Thermodynamics
card plotted error bars for means not determined. The Viewer's overlay
followed the live poll, not the frame played, and a fit to the deposited
structure sent the molecule out of view.

**Fixed:** the folded strip's links had no names; the Analysis and Report
pages ran sideways on a phone; All studies' pinned column covered the
numbers; the sidebar's run card ran under its foot; the study menu took no
arrow keys, the page had no skip link and the Overview's Tab order jumped;
the NVT/NPT line on the charts was late; Recent and Cmd+K gave IDs that
could not be told apart; the Files page's columns shifted; units read
`nm^3` and `e+04`; a trajectory analysed opened an empty narration panel.
Selections half written are said in a sentence, never applied in part.

**Fixed:** a selection property given no value was dropped from the
sentence; Analyze again and Write it again on a study that ran only part of
its plan analysed phases it never ran, and Compare two studies listed the
phases and analyses one study never reached as differences. A mean withheld
for want of a longer run, the trajectory's or a thermodynamic one, says how
much longer it needs from the count it was withheld on, and under one
independent sample is said as such, not 0. Lengths under a nanosecond are
given in picoseconds. A config file with something worth knowing reads as
its checks passing, with what to do. The run's speed beside its fix is the
speed production ran at, as the fix is priced; a lone sample is plotted
where it was taken, the NVT/NPT line only where a run reached NPT, and a
speed of 0 is not plotted.

**Fixed:** a study carried on in pieces had its energy, temperature and
density read from its first piece alone: on the Overview, in the
thermodynamics analysis, in the report's convergence and on the dashboard.
Each piece's `energy.csv` is now read as the joined trajectory holds it,
each piece's clock carried on, and a piece without its record is said, not
passed over. The Convergence panel's time is given in picoseconds under a
nanosecond.

### The Agent beside the page, and a run's notice, as the page changes

**Fixed:** Ctrl+J (⌘J) pressed just as the Agent page opened went back
beside the page before, and the drawer closed again a moment later, leaving
that page with no Agent beside it. The drawer now closes only while the
Agent page is still the one shown.

**Fixed:** with **Notify when a run ends** ticked, a run that ended at the
page's next look after it opened gave no notice: the run was known by the
name shown, which is the dashboard's own until the study's records arrive.
A run is now known by when its live record says it started. The tab's title
names the study as soon as its records arrive, where it read "FastMDXplora
Live" until the next look.

### Other machines from Python and from an AI app

**Added:** `fastmdxplora.remote.api`, what `fastmdx remote` does at a
terminal for a program: the machines as recorded, a send planned and then
made, a job's status, the sizes a fetch would bring, the fetch, a cancel,
and an install run only with a yes to the exact plan shown (used once, gone
after ten minutes). It reaches only machines inspected at a terminal and
never prompts: a machine whose `ssh` asks for a password is reached only
while `fastmdx remote` keeps a sign-in open.

**Added:** an AI app (`fastmdx mcp`) reaches your machines too:
`list_machines`, `start_study` with `machine`, `remote_status`,
`fetch_study` and `cancel_study`. A study is sent only once you agree when
asked, with every file it sends and its size; where the AI app cannot ask
you, nothing is sent (`remote.send.unconfirmed`). A fetch says each size
first, and one of 100 MB or more is not made unasked
(`remote.fetch.unconfirmed`). An AI app reaches only jobs whose results come
back into its workspace, and never installs anything.

**Changed:** only the files in the folder holding a Config travel with it to
another machine, from the command line too (`remote.input.outside`). Links
are followed as the copy follows them, and a folder with a link leading out
is refused. A prepared study named by `simulation.setup_from` or
`simulation.resume_from` may sit beside the folder when its manifest is one
FastMDXplora wrote. A Config in your home folder is refused. Nothing in
`.ssh` or another place keys and credentials are kept (FastMDXplora's own
settings too) is sent, named or inside a folder that travels; the link and
key checks are made again as the copy starts. Your defaults here travel in
the Config, and the run there takes none of the machine's (`--no-defaults`).
Before, any file the Config named anywhere on the computer was sent.

**Changed:** studies sent to a workstation share its GPUs where they fit.
Each send goes to a GPU it fits on, the one with the fewest studies from
here and then the most free memory, pinned by its UUID; a config that names
its own GPUs keeps them. The plan says each GPU's room and the jobs from
here running there. A study that needs more than is free, for as many runs
as it runs at once, is refused (`remote.machine.no_room`; `--dry-run` says
so and still shows the plan), asked again under a lock at the send and once
more as the run starts. The need is learned from the GPU runs measured on
that machine, by particles and precision, never scaled from another size by
particles alone: up to the largest size measured, never below the most a run
of its size or smaller held, carried on as it rose up to the most a larger
run held; past it, a line through the most each size held, or the most held
carried on as steeply as it rose from sizes a tenth of the span apart,
whichever is more, so neither a size that held less nor two sizes close
together sets it; where those runs do not reach a study's size, or its size
cannot be worked out here, it is not known and nothing is refused. Runs are
counted where the explorer puts them, each round of a study run until it is
determined and the pull that seeds an umbrella's windows included, and only
among the GPUs the account's own `CUDA_VISIBLE_DEVICES` gives.
`--force-overwrite` no longer replaces a job still waiting or running
(`environment.path.exists`); cancel it first. No send is made, forced or
not, while a job of that name works in its folder on the machine (on a
workstation read from `/proc`, where it has one; on a cluster from the
account's queue), or while one of that name was last read waiting or running
on another machine. A job whose script was killed while its run goes on
reads as running, and `cancel` stops its run. What a workstation job's run
leaves going once the job has ended (an explorer that died with its runs
going) is said, and `cancel` asks it to stop by an id only that send's run
carries, never by the folder or the name. Each process is asked once: the
machine keeps each stop asked, a cancel within ten minutes of one sends
nothing more (a run told twice stops at once, without its checkpoint), and
one after that stops them at once and says so. A job's number given to
another process after a restart is not read as the job, and on a Mac, which
has no `setsid`, a job is a process group of its own. On a cluster, the
job's folder is compared as the machine resolves it, so one reached through
a link is found, and a refusal names the job's number. `--partition` and
`--time` take letters, digits and `_ . , : + -` only, at most 64. A
cluster's job whose queue does not answer keeps its state, where it was read
as failed; one the queue no longer knows, with no accounting to say how it
ended, reads as failed; the queue's warnings are not read as a state, and a
job waiting again in the queue is read as waiting. A cluster job asks not to
be requeued, and keeps the last run's exit code until the cluster takes a
job sent again. The queue's word and its accounting's are read apart:
accounting that says a job the queue no longer knows is waiting or running
is not believed. A cancel the cluster does not take is refused
(`remote.job.cancel_not_taken`), and a job that has ended keeps how it
ended; one last read as failed whose queue does not answer is neither
signalled nor fetched. A job waiting in the queue says why, a hold above
all. A machine record with fields of the wrong kind is refused by name, and
the listings go on past it.

**Changed:** a fetch copies into a folder of its own inside the results
folder, takes out links, named pipes and set-id bits, and moves the results
into place once all of it has been looked over; a fetch again copies only
what changed, and goes on after one that failed. The job's log comes back as
its last MiB, and the run's own process records and any
`fastmdx-defaults.yml` stay on the machine. A job's record names its results
folder as an absolute path, and a record that is not one FastMDXplora wrote
is refused (`remote.job.unknown`). `cancel` asks the machine first, so a job
that ended is not signalled. The install plan's commands are quoted word by
word for the shell that runs them, and an image is copied into the machine's
own home.

### The Agent page, as the Agent

**Changed:** the Agent page and `fastmdx agent` speak as the Agent: its AI
model is named only in its settings ("Thinking...", "What I read for this
reply", "From this study's records"), and its replies are set in Inter. Its
icon beside each reply says what it is doing (working, waiting for you,
done, could not finish), and each look is said as it happens and named
after it with what it found ("Looked up "trp-cage" in the PDB"), where four
of the Agent's tools were shown by their code names. A refusal by the
software is one line in view; a format repair and "Accepted first time"
are not shown.

**Changed:** each Config the Agent writes is a version of the study: what
changed from the version before, each value with where it came from (you
asked, your default, the Agent's choice with its reason, or the default),
and **Run on this machine** on the newest only, with **Open in the builder**
and **More** for the file actions. An older version folds to one line with
**Show** and **Use this version**. Before, every version kept its own Run
button, so a study replaced by an edit could still be run.

**Changed:** a question's candidates are buttons, and the next message is
sent as it is (it was joined to the question whatever it said); a run or a
stop not plainly asked for is confirmed with **Run it** / **Not now** or
**Stop it** / **Keep running** (typing yes still works); a run is said under
the message that started it, with **Watch on the Overview** and **Stop**
(its "Started" was said in the Config's card two messages up).

**Added:** when a run the Agent started ends, what it found, from the
study's records (`POST /api/agent/run-summary`), so it costs no tokens; the
message box's words follow the situation; **Useful** or **Wrong** on each
reply, kept with the conversation, beside the tokens it took. On a phone,
the bar carries FastMDXplora's mark and the conversations behind one icon
(the sidebar's lists of them had filled it), and the Agent's settings say
nothing with an em dash and style the key field.

**Fixed:** a study of several runs records its process at its top, as one
run does, so a GUI opened on it while it runs finds it running and can stop
it, `stop_study` from an AI app reaches it, and it is one study going, not
one for each run inside it.

### A shared study opened from its DOI

**Added:** `fastmdx gui --open SOURCE` (`--open-into DIR`,
`--open-most-gb GB`) and **Open a shared study** on All studies take a
shared study's DOI, its Zenodo address or its zip, and open nothing until
every file is the one the packing list names: downloaded up to a limit and
checked against Zenodo's MD5, unpacked only inside a folder of its own,
nothing unlisted and nothing packing never writes
(`environment.share.unsafe`, `unverified`, `too_large`). The study's
folder is then put back in its records, and where it came from kept in
`shared_from.json`. Nothing in an archive is run.

### A shared study made a draft on Zenodo

**Added:** `--share-to zenodo` (or `zenodo-sandbox`) with `--share` makes a
draft on Zenodo from the token in `ZENODO_TOKEN`: the study packed first,
the draft's DOI reserved and written into the archive as its own, the
archive uploaded and the description filled in from the records. It never
publishes. The study keeps the record in `shared_to.json`: shared again
before publishing, the same draft is made again; after, a new version.

### A study shared as one file

**Added:** `fastmdx report --output STUDY --share FILE` packs a finished
study as one zip in a published format, RO-Crate 1.2: its files as its
folder lays them out (by default what its pages read; `--share-all` for
every file) and `ro-crate-metadata.json`, which lists each with its role,
size and SHA-256, under a profile of FastMDXplora's own
(`https://w3id.org/fastmdxplora/study/1.0`, `docs/sharing.md`), with the
licence (`--share-license`, CC-BY-4.0) and authors (`--share-author
"NAME;ORCID"`). Never in it: the Agent's conversations, the record of the
process that ran it, tags and notes, the Viewer's scratch, what `--rerun`
set aside, deposits, dot files. The study's folder, any home folder and the
computer's name are said as placeholders in every text file, and the
archive is not written while one is left (`environment.share.unscrubbed`).
The same study packed the same day is the same bytes.

### A frame is shown at the time it was written

**Fixed:** the Viewer spread a trajectory's frames evenly from 0 to the
run's length: 100 frames of 10 ns read 0, 0.101, ... 10 ns where OpenMM
wrote them at 0.1, 0.2, ... 10, so a frame was a frame's spacing from the
same frame on the Analysis page. Frame k is now shown at k + 1 saving
intervals, the clock the analyses plot, the interval read from what the
analyses read the trajectory at, else from the run's saving interval and
timestep (as Derrick Kwan's `fix/viewer-recorded-frame-times` reads it).
Frames written before are given their times when next read. A study moved
or shared, whose records name the trajectory where it was read, has its
analyses' series linked to the frames again.

### No time is given to frames a run's integrator spaced itself

**Fixed:** a run with `variable_langevin` or `variable_verlet` writes a
frame every so many steps, and its steps are not of one length, so the
steps between frames times the timestep is no clock. The analyses plotted
such a run against that product, a joined run recorded it, the Viewer
spread its frames from 0 to the run's length and timed its live snapshots
by it. Now none of them gives a time (`simulation.runner.chose_its_own_step`,
from the run's record, or its study's config while it runs): the analyses
plot against the frame, the Viewer shows the frame's number, and the
Analysis page plots by frame a study analysed before; that study's own
figures and data keep the old axis until it is analysed again
(`fastmdx analyze --rerun`). From Prince Otegbulu (#51) and Derrick Kwan
(#52).

### A report lists the settings given, not where the study ran

**Fixed:** a report's methods listed what setup worked out for itself
(`_retained_pdb`, `_repaired` and the rest), each an absolute path, so every
report and every copy shared printed the folder the study ran in, the home
folder among it. They are left out; the seed setup drew is said on
`random_seed` ("drawn for this study", as the Reproducibility section says it), and a file inside the study is
named from its folder (`setup/ligands/BEN.sdf`). A report written before
keeps its text until it is written again (`fastmdx report --rerun`).

### The Report page links only what the study holds

**Fixed:** a study shared without its standalone page (the demo leaves it
out) showed `Dashboard: dashboard.html` as the first link on the Report
page, and it went nowhere. A link to a file the study does not hold is shown
as its words, and the report's line naming the standalone page is left out
while the page is not there. The report on disk is unchanged.

### The Files page, in the order the study ran

**Changed:** the Files page was every file in cards of two across, grouped
by kind, a figure in one card and its data in another: 9,700 pixels for a
study of 435 files. It now opens with **What you came for**: the
trajectory with the topology it is read with (its frames, time and atoms
said, a zip of the two, and the `md.load` line that reads them), the
report, the bundle, the system as simulated, the final state and the
configuration. Then the space each phase takes, and the phases in the
order the study ran them, a row a file: what it is in words, where it is,
its size and when it was written, with a preview in the side panel, a
download, and a menu to open it in a tab, copy its full path, show it
in Finder (Explorer, or its folder; on the person's own computer) or
copy its SHA-256. Each analysis
is a row under what it studies, with its figure, the mean it recorded
where its error was determined, its files and **Open in Analysis**. The
run record, what `--rerun` set aside and the scratch (the Viewer's,
written again from the trajectory when needed, and the live view's
snapshots) are folded, the snapshots one row; **Clear scratch…** removes
it on the person's own computer after saying how much would go and that
the snapshots go for good, judging each run by its own record: never
what a run still going needs, nor the snapshots of a run with no
trajectory or one that failed or ended without saying so.
**Find a file**, a filter by kind, a sort, **Folder view**, and a run
picker for a study of several runs. **Prepare a data deposit** writes
one zip for a data repository into the study's `deposit/` folder: the
files ticked by what they are, a `README.md` written from the study's
records (its methods, software, how to read the trajectory, every file
and what it is, how to cite) and `SHA256SUMS` for `sha256sum -c`; never
the scratch, what was set aside, the bundle or an earlier deposit; the
checkpoint and a joined study's segments only when ticked; a figure
without a twin of the kind chosen, and the report's pictures, kept; not
while the study runs (`deposit.py`). Rendered by the server
(`gui/files_page.py`, `GET /api/files-page`), compressed for a remote
browser, and rendered again only when the study's files change. The
report's standalone dashboard carries the same page, rendered by the same
code and worked by the same script, its links to the files beside it
and without what the bundle it travels in leaves out;
the side panel's Files tab lists the live view's snapshots as one line.

**Fixed:** `production.dcd` holds the atoms the run saved, without the
water by default, and only `trajectory_topology.pdb` describes them; the
page offered the solvated `topology.pdb` beside it and listed the file
that loads it unlabelled in the folded record. Each trajectory now names
the topology it is read with. What `--rerun` set aside was listed among the
analyses and figures that replaced it, two of every title. Copy path
copied the path inside the study; on the person's own computer it copies
the full path. A file was read whole into memory to be sent, with
`no-store`; it is sent a megabyte at a time, a range on request so a
download resumes, and not again while the browser's copy is current.
The project bundle carried the live view's 200 snapshots (52 MB beside a
7.8 MB trajectory); the Viewer's and the live view's scratch, the windows
set aside and data deposits are left out of it. One reading of what
each file is (`study_files.py`) serves the page, the bundle and the
deposit.

### A pull request's co-authors sign the contributor agreement too

**Everyone a commit credits is asked to sign.** The contributor agreement's
check read only each commit's author, so a pull request porting another
person's work, with a `Co-authored-by:` line for them, passed with the
porter's signature alone. A second job in `.github/workflows/cla.yml`
(`scripts/cla_co_authors.py`) reads each commit's message for
`Co-authored-by:` lines, a line written after a literal `\n` included, and
for `(cherry picked from commit ...)`, finds each person's GitHub account
from a commit GitHub has linked to their address, and asks those who have
not signed, with the same sentence, recorded with the other signatures. Its
verdict is the status `Contributor agreement / co-authors` on the pull
request; one comment there says who is left.

### A saved view says what it shows

**A note in a line with a saved view.** Saving a view in the Viewer's Saved
views now takes a note beside its name ("the loop open at 4 ns"), kept in
`viewer_views.json` (one line, at most 500 characters; anything else is
refused and said), shown under the list when the view is chosen and on
hover over its name, and listed to an AI app by `views_of_study`. From the
research bookmarks of Prince Otegbulu (#51) and Derrick Kwan (#52).

### What the AI model was sent, and what the page shows it

**Under each reply of the Agent, what the AI model was sent.** Each time the
AI model was asked for a reply, what it was given is kept beside the
conversation: replying by tool calls, the system prompt (once), the tools
declared and the messages it had not been given before, a look's result
among them; in text, each prompt (`agent/receipt.py`, each text bounded,
`agent/conversations/receipts/<sha256>.json`, the newest 100, the system
prompt kept once by its SHA-256). The reply names it by its digest, and the
fold **What the AI model was sent** reads it when opened, checked against
that digest (`GET /api/agent/receipt`, private as the conversations are).
**The Agent knows what the page shows**: the study, the frame, the
representation, colouring and superposition, and the residues chosen
(`currentViewHints`), given to its `current_view` tool as where to look,
never as what is so; the tool reads the facts from the study's records, and
reads the page's own view, never one the AI model writes. A message about a
study that is no longer the one open, or a reply that comes back after
another study was opened, is refused (`agent.view.changed`), and what was
sent is kept with the study it was about. From the context-aware Agent of
Prince Otegbulu (#51) and Derrick Kwan (#52).

### What preparation did to the structure, step by step

**`setup.preparation_audit: true` keeps a record of each step of the
preparation.** The structure as supplied, as resolved, after each model,
chain and heterogen choice, after each PDBFixer step (mutations, heterogens
removed, missing residues and atoms added, residues replaced, hydrogens
added at the pH) and as the system saved, each with its SHA-256, its counts
of atoms, residues, bonds and hydrogens, and a copy of the file (at most 16
MB each, 64 MB in all), in `setup/preparation_audit.json` and
`setup/audit/`; a preparation that stops says so. It observes and never
chooses: the system and state prepared are the same byte for byte with it
and without it, a capture that fails is said as a warning and setup goes
on, and the record says that hydrogens added do not by themselves establish
a protonation state. Off by default. From the preparation audit of Prince
Otegbulu (#51) and Derrick Kwan (#52).

### The demo study is fetched the first time it is opened

**Changed:** the demo study (trypsin with benzamidine, 3PTB) is not in the
package: packaged, it is about 16 MB (11 MB compressed) for a study most
people open once. `fastmdx gui --demo` and **Open the demo study** fetch it
the first time from where `demo/3ptb.source.json` says, check it against
the SHA-256 recorded there (`environment.demo.unverified` where it does not
match; nothing is kept), and keep it in `~/.cache/fastmdxplora/demo`.
`scripts/make_demo.py --zip FILE` writes the archive, the same bytes for the
same folder, and says its SHA-256 and size; it leaves out the report's
downloads and what a finished study is not shown from (the run's live
snapshots, the SVG beside each figure, the clusters' medoid structures, the
standalone page), and keeps what the pages read. The demo study is not yet
published for 2.6.0: `--demo` says so (`environment.demo.absent`) and
**Open the demo study** is not shown.

### A live frame shows a bound ligand in its pocket

**Fixed:** the Viewer's live and last frame, and the Overview's picture of
the run, showed a ligand that never left its pocket a box length away from
the protein. A snapshot wraps each molecule into the box on its own, and
its CRYST1 was the box the run started with, not the one a barostat had
made since. Each snapshot now records the box of its moment, and every
reader of it (the structure, its coordinates, its DSSP, and the frames
played while a run is going) is sent it made whole and centred on the
protein, as the trajectory is. A snapshot written before is imaged in the
box of the trajectory's last frame.

### A run stopped by Ctrl+C says so; an interrupted one is offered its fix

**Fixed:** a second Ctrl+C, or one outside production, ended a study with
no end written: the KeyboardInterrupt passed every handler, the record of
the run's process was removed as it exited, and the study read Running
until a day of silence. The phase it was in now records the stop as the
retryable `simulation.run.stopped`, the Manifest and resolved config are
written, `fastmdx resume` carries it on, and the command exits 130. A
stopped run's live record says `stopped` rather than `failed`, keeping the
stage it was in, and the page says Stopped with what would fix it.

**Added:** `simulation.run.interrupted`, for a run that ended without
recording its end. **What would fix it** offers `fastmdx resume` for it,
priced at what remains; the GUI runs it only where the run's process was
seen to be gone, and after a day of silence says to look where it runs
first. The sidebar's progress card links to it.

### Chats on the folded sidebar

**Added:** folded to its strip, the sidebar keeps Chats as an icon; a click
shows the chats beside the strip, **New chat** first, as Recent does.

### The Config Builder in five steps, beside the study

**Changed:** the Config Builder (subtitle "Configure a new MD simulation and
analysis") asks in five steps, in the order a study is decided: **Start**,
**System**, **Protocol**, **Analysis and report** and **Review**, with a bar
of the steps that follows the page. Beside them, the study as it stands:
whether its checks pass (the server's validator, a moment after each
change), what setup will build, what was changed with a revert for each, the
Config, the command and the Python script, and **Run on this machine** with
the other actions always in view (where the page is narrow, as with the
Agent open beside it, a bar at its foot). Each group shows its essential
settings (`ESSENTIAL` in the schema) and **Show more** the rest; a setting
changed is shown whatever its tier. Each has a label and a unit from its
name, its default, what it does when left unset (`UNSET_MEANS`), its help's
first sentence with **More**, and a dot and a revert once changed. **Find a
setting** shows only the settings named. The starting point is three cards;
a study of several systems is a table of systems, each with what its file
holds; how long it runs is a fixed length or until it is determined;
replicas are a choice of 1, 3, 5, other seeds or the NMR models; enhanced
sampling is a row of cards, each block a field per setting with **Edit as
YAML**. The analyses are under the Analysis page's themes, and one this
study leaves nothing for says why (`gui/applicable.py`: no ligand, no
membrane, no water in the frames, an NMR entry's B-factors, a bias not run);
a distance between two groups the study names runs where it is chosen. **Or
describe the study to the Agent** opens the Agent beside the form. The form
is saved in the browser for each person, so a reload loses nothing; Reset
puts every setting back.

**Fixed:** a list of choices with no default showed its first choice: a
protein in water read as embedded in POPC, and choosing it back wrote
`membrane: POPC`; each now starts at "Not set" with what that means. Tab
out of a changed setting landed on the page, because every change built the
form again; a change now builds its field and the summary only. A study of
several systems opened in the form came back as its first, its names and
its systems' own settings dropped; the Python script dropped a system's
name and the command ran it as `s1` (it now says it cannot carry one). A
temperature, a production length and a timestep were text boxes, and a
limit the schema declares (pH 0 to 14) was said only by the server; an
example in an empty box read as a value and is now "e.g.". An Agent's reply
loaded its config into the builder to price itself, over whatever was being
written there; it now reads its own. **Run here** is **Run on this
machine**.

### The Agent's instructions cached for an hour on its page

**Added:** how long Anthropic keeps the Agent's instructions in its cache,
**Keep the instructions cached** in the Agent's settings and in `fastmdx
agent model`: `auto` (an hour on the Agent page, five minutes from the
command line), `1h` or `5m`. On the page a reply after a pause of more than
five minutes wrote the 17,900 tokens of instructions again at 1.25 times
the input price; kept for an hour they are written once at twice it and
read at a tenth.

### Your defaults, and the Agent finds a structure by its name

**Added:** `fastmdx-defaults.yml`, your lab's usual values (310 K, a pH,
a force field) written once in the folder your studies are kept in. The
nearest one up from a study's folder, stopping at the home folder, fills
what a new study leaves unset, from the command line, the GUI's Run, the
Config Builder (marked **Your default**), the Agent and an AI app
(`check_study`, `save_study`). A value the config gives, `null` included,
is kept; a swept setting, a continuation and a phase run again (from the
study's record or a config) are left alone; `analysis.include` is not filled
beside a study's `analysis.exclude`; a config they would make the validator
refuse is refused naming the file; the file never says what is simulated. Each value filled is said
as the run starts and recorded in `decisions` with `source:
fastmdx-defaults.yml`, so **Why these settings** names it.
`fastmdx explore --no-defaults` runs without them; `fastmdx config` names
them under its template (`config/defaults_file.py`).

**Added:** `find_structure`, for the Agent and for `fastmdx mcp`: the PDB
entries a name answers to, by the names entries give their molecules or
their titles, grouped by protein with the most studied first, each by its
best-resolved entry of the protein alone and the first such entry
determined (2VB1 and 1LYZ for hen lysozyme, 2RJY and 1VII for the villin
headpiece), with its method, resolution, chains and ligands; for a designed
peptide, the entries the first determined first (1L2Y for trp-cage);
AlphaFold DB's models, with their mean pLDDT, where the PDB holds none or
where asked. Offline, or answered with an error, it says so and offers
nothing; a search takes at most a minute; answers are kept for a week
(`structure_search.py`). The
six names and identifiers written into the Agent's instructions are gone:
"trpcage" had been written as 1UAO, chignolin. The Agent looks a name up,
names the identifier back with what it is, and asks which where more than
one fits.

**Added:** `list_studies` and `compare_studies` for the Agent, the ones
`fastmdx mcp` has, written once for both (`workspace_studies.py`); a study
holding a link out of the workspace is neither listed nor read by the
Agent either.

**Changed:** the turns of a conversation before its last 12 are kept by
their first sentence (up to 48), not dropped. The AI model offered first
is the newest of the default's family the provider lists (the newest
`claude-sonnet`, the newest `gpt-N`), the written one only where the
provider cannot be asked; a stored key is sent only to the provider and
address it was stored for. `fastmdx agent` says a reply as a terminal shows
it: "Asking the AI model...", no Markdown emphasis, "Accepted first time.",
and the tokens written to the cache said apart from those read from it.

### The Agent replies by tool calls

**Changed:** where the AI model takes tool calls, the Agent declares its
tools to the provider and the reply comes as data: `propose_config` with
the config, a reason for each setting it set and a sentence beside it;
`ask_person` with a question and its candidates; `act` with an action and
what it takes; `show_scene` beside an answer; and the six looks, typed. A
plain answer is the reply's text. The rules are the same: the validator is
the only judge, a look is not an attempt, a structural refusal is answered
and a semantic one ends the loop, and the software confirms a run the
person's own words did not plainly ask for and every stop. Each reason is
written into the study's `decisions`, so the report's **Why these
settings** says why each was chosen: as the person's only where the
request itself states the value, a decision already the person's kept as
it is, and a reason about anything but a setting set aside and said. A
decision may now be about `systems` and `sweep`. The page shows the
sentence beside a config under it, and a question's candidates with it;
an AI app's `ask_agent` is given both, and a proposed scene. The instructions, the tools and the config language are sent
as a system prompt the provider caches, before what changes from one
message to the next; with content blocks each conversation so far is cached
too. What each reply cost is recorded (calls, tokens in, cached and out),
said by `fastmdx agent` and given to the page. A rate limit or an
overloaded service (429, 502, 503, 504, 529) is asked again after the wait
the provider gives, else 1, 2 and 4 seconds. A server that says on a
conversation's first message that it takes no tools is asked in the text
protocol from then on, noted for that provider, AI model and address, and
Settings says so; a refusal that only mentions tools is said as the fault
it is. A provider's error that quotes the key back has it replaced. A
model an AI app lends to `ask_agent` is asked in text, and the evaluation
harnesses ask as their counts were registered (`as_registered`).

**Changed:** a refusal is answered with what would fix it, within what the
refusal registry lets be said (the permitted values, the setting's name, an
install command; nothing where the answer is a scientific judgement), as
the builder, the Agent's `check_config` and an AI app's `check_study`
already said it.

**Fixed:** in the text protocol, a repair was sent alone: the refusal and
the reply, without the request, the config language, the conversation or
the run (200 to 700 characters), so the AI model could patch what it was
shown and not read again what was asked; it now carries them. A sentence
before the YAML was read as a key and refused, and a fence or the YAML with
a sentence after it was refused as unreadable; each cost an attempt, and
the config is now taken from among the prose, a misspelled key kept to be
refused by name. The Agent was given the config a run used as its resolved
file, a hundred lines of defaults and nulls cut at 4,000 characters (3,152
for a 40 ps study, 41 of its lines `null`); it is given the config as
written, or the resolved one without what nobody decided. `fastmdx agent`
said it gave up when the reply was an answer; it says the answer.

### Why a setting has its value: `decisions`

**Added:** a top-level `decisions` block: for a setting by its dotted name
(`setup.ph`, `budget_hours`, `execution.mode`), `why`, and optionally
`source` (`person`, `agent`, or a reference) and `alternatives`. A name that
is not a setting, or an entry without a `why`, is refused with the nearest
spelling. The resolved config and the Python script carry it, the report
gives each reason beside its value under **Why these settings**, the command
line takes `--decisions`, and the Config Builder writes it from **Why this
value?** (a reason rewritten there is the person's; one for a setting taken
back, or of a phase not run, is left out).

### The Viewer's tools on a rail, its keys on ?, its ground the scheme's

**Changed:** the settings beside the molecule were sixteen sections one
under the other. Each is now a button on a rail at the column's edge,
named on hover, and the column shows the one chosen, kept in the browser;
a section the study has nothing for has no button, and what is picked and
measured is shown under every tool. `[` and `]` choose the tool above or
below, and the arrows move along the rail. The keys, a line under the
title, are listed by **?** or the **Keys** button. The molecule was on
black on the Light scheme too: it is on the scheme's ground now, white on
Light, unless a ground is chosen (Preferences, **As the scheme** by
default, or the ground button).

### Go to anything by typing it

**Added:** ⌘K (Ctrl+K off a Mac) opens a field that finds a page, a study
under Recent, an analysis of the study open, a tool of the Viewer, a
scheme, Preferences, Cite or the Viewer's keys by the words typed, chosen
with the arrows and Enter.

### A run's progress in the tab's title, and a notice when it ends

**Added:** while a run goes on, the tab's title begins with how far it is
("42% · 1L2Y"), so a run is followed from another tab. **Notify when a run
ends** in Preferences shows the browser's notice as the run completes,
stops or fails: only a run seen running in the page, never on opening a
finished study. The browser asks once; refused, the setting is unticked
and says so.

### All studies as a table

**Added:** **Cards** and **Table** on All studies. The table gives a row a
study: its name (which opens it), system, state as its light, when it
began, its first means and its tags, sorted by any column's head (a study
without the value last either way), narrowed by the search as the cards
are, and kept as chosen.

### Everyday buttons as line icons

**Changed:** the everyday buttons are line icons, each named on hover and
to a screen reader. On All studies: Open, Tag (marked with a dot once a
study has tags), Compare, Clear and Every study. In the Config Builder:
Reset, Download config, Copy the command, Download a script, Open and
change it, Browse, a reason's Edit and Remove, and each Remove and back to
the default. On Files: Open in Analysis, and the preview's Download and
Open in a new tab. On Analysis: Download CSV. In the Viewer: Copy, Center,
Show, Save the view, Compare, Stop comparing, Clear the pair, Clear the
atoms picked and Remove the study beside. In the Agent: Conversations, New
conversation, Open as a page, a message's Copy, Edit and Retry, an
attachment's Remove, Show it in the Viewer and Open in the builder. On the
Overview: Reset zoom on the live charts and Copy; Cite's Copy; and the
study bar's View and Back to the study. A copy in the Viewer, of the
Overview's methods or in Cite shows a tick for a moment, and the page's
notice says it was copied (or, where it could not be, to select the text).
Buttons that run or write something, a dialog's answers, tabs, menus (the
Agent's More among them), the Viewer's show and hide switches and the
Agent's starting questions keep their words. The page's scripts draw their
icons from the GUI's one set (`static/icons.js`), where four had copies of
their own.

### A page's actions below its name where they do not fit beside it

**Fixed:** in a narrow centre column (both side columns open, under about
1,080 px), All studies' actions ran left over the page's name and under
the sidebar, and at 900 px Analysis's reached its name. A page's actions now
stay on one line beside the name where they fit and wrap in their own room
where they do not; the name never gives way, what follows it does; the
search field on All studies starts at its least width and grows where
there is room.

### Look in another folder and Open a shared study as line icons

**Changed:** on All studies, **Look in another folder** (a folder with a
magnifier) and **Open a shared study** (an archive with an arrow, shown
pressed while its form is open) are line icons named on hover. As words
they took 284 px, and the header's actions ran out over the page's name
and under the sidebar in a window narrower than about 1,250 px with both
side columns open; they now keep to one line beside the name down to
about 1,100 px.

### The search on All studies beside its buttons

**Fixed:** the search field on All studies ran over the **Cards** and
**Table** buttons beside it, so a click on either reached the field (its
magnifier's wrapper gave way below the field's own least width). The
wrapper now keeps that width and the field fills it.

### The demo study opens before any study is run

**Added:** `fastmdx gui --demo [DIR]` copies the demo study, trypsin with
benzamidine (3PTB) run for 10 ns, into DIR (the current folder by default)
and opens it, and **Open the demo study** on an empty Overview does the
same in the folder the GUI puts new studies in; a copy never goes over
anything there, and the paths its records hold are made the copy's.
`src/fastmdxplora/demo/3ptb.yml` is the study it is made from on a GPU, and
`scripts/make_demo.py` packages the finished study (without what only a
run needs, recording the release and the run). Until a release carries
the study, both say the installation has none.

### A study's card is plotted in the page's colours

**Changed:** each card on All studies showed the first figure its study
plotted, white on the dark scheme, and a study with no figure its backbone
on white. A card now plots its first measure's series from its numbers in
the scheme's colours, with the part its mean is taken over shaded and the
mean dashed; the backbone is rendered for the scheme, on the dark one with
no white behind it. Both follow a change of scheme. A study whose figure has
no numbers beside it keeps its figure.

### An analysis's other figures are plotted in the page's colours

**Changed:** on the Analysis page only an analysis's own series was plotted
from its numbers; every other figure was the picture the analysis wrote,
white on the dark scheme, with nothing to point at. Secondary structure
(residue against time, in its three classes), each frame's cluster, the
clusters' populations, the hierarchy (each merge below the cut in its
cluster's colour), the RMSD between frames, a projection coloured by time,
its free-energy landscape and the backbone dihedrals' density are now
plotted from the numbers each was made from, in the scheme's colours, and
plotted again when the scheme changes. The value, time and frame are given
under the pointer, and a frame, or a cluster's medoid, opens in the Viewer.
The figure the analysis wrote is a click away, and is still the one in the
report and the one to download.

### A stage that stopped or failed is said first

**Changed:** the sidebar's progress card and the standalone dashboard said
*Failed in simulation* and *Stopped in NPT*. They now say the stage first,
as the phases are said: *Simulation failed*, *NPT stopped*.

### The Overview leads with what the study determined

**Changed:** the Overview opened on a health card that said *Completed*
with *Ok* beside it, six charts the width of the page plotted against the
sample index, seven cards repeating the health card's numbers and a table
of phases each marked *Ok*; what the analyses determined came last. It now
opens on the study in a line, its state and what it ran, then each mean the
analyses recorded as a tile, said as the Analysis page says it, marked
*Determined* or *Not determined* with the reason on hover, with its series
beside it and the part the mean is taken over shaded, and RMSF as bars over
its residues. A tile opens its analysis. Then the run: the molecule, each
phase with how long it took, and its length, frames, atoms, platform and
wall time. Then its thermodynamics two a row, timed from the start of
production with the equilibration shaded before 0, the temperature against
its target, and each headed by its mean over the production: the
thermodynamics analysis's own where it recorded one, else taken from the
live record with the error the analyses would give it, or none where the
production holds too few independent samples, and none for a density whose
box volume was held. The axis is fitted to the production, and a value of
the equilibration beyond it is marked at its edge. One time is pointed at
on every plot and tile at once. A study still running keeps its health and
charts first; one that ended well has no health card, and one that did not
leads with what happened. The methods are folded under the rest. The
dashboard a study writes beside its report keeps its cards.

### The live charts show the whole run

**Fixed:** the Overview's charts were given the newest 500 samples of the
live record, so a long run's charts showed its last stretch, without its
equilibration or most of its production. They are now given the whole run,
thinned evenly to the samples the Chart history setting keeps (600 unless
changed), keeping its first and last samples and each change of stage.

### Hints are shown in the page's own style

**Changed:** every hint in the GUI was the browser's own box, square and in
the system's colours whatever the scheme. A hint is now a rounded box in the
scheme's colours, shown after a moment on the pointer, at once on keyboard
focus, and moved or put away as its element scrolls, is pressed or Escape
is pressed. A screen reader is told it as the element's description. The
standalone dashboard shows its hints the same way.

### Recent keeps each name's ends and shows each study's state as a light

**Changed:** a long name under Recent was cut at its end, where studies of
one system differ, while the active study's folder below it gave up its
middle; each name now gives up its middle too, fitted again as the sidebar
is widened or narrowed. Each study's state, a grey word beside its name, is
now a light: green completed, amber stopped, red failed, an amber ring for
interrupted or incomplete, a grey ring for not started, and the accent,
pulsing, while it runs. The word is on hover, with the study's folder, and
is read out with the name.

### A run that ended without saying so is interrupted, not running

**Fixed:** a run whose live record still said it was running, because it
ended without writing its end (the machine restarted, or its job was ended
by a scheduler or by hand), was shown as running for as long as the record
stayed: weeks later the active study read *Running* with time left, and All
studies said running or, with no manifest written yet, not started. Where
the run's process record was written in this machine's boot and process
namespace its process is now asked: gone, or its number given to a process
begun since, the run has ended. A live process is never taken for gone
because its command line is not `fastmdx`'s, as a run started from a script,
a notebook or a pool's worker has such a command line. With no process here
to ask, a day without a word from the run decides, and the page says that
is all it knows. Such a study reads *Interrupted*, with the stage it was in
and its last update, in the sidebar, on the Overview, on All studies and
to the Agent. A run of the Python API that had taken every step it planned,
which writes no end of its own, reads *Completed*.

### FastMDXplora has its own mark

**Changed:** the tab's icon and the mark over the folded sidebar were the
AAi Research Lab's logo, a picture of the lab rather than of the software.
They are now FastMDXplora's own line mark, a three-atom molecule going
right with each atom's trail behind it: white on a black tile as the tab's
icon, and in the accent over the folded sidebar. The lab's logo stays the
avatar at the foot of the sidebar. `scripts/make_mark.py` makes the mark
from its atoms, bonds and trails, writes the tab's icon and checks that
what ships matches it. A hosted GUI's `--product-logo` still replaces all
three.

### The Viewer's column no longer scrolls onto the ground

**Fixed:** with the sidebar folded and the side panel closed, the Viewer's
column scrolled about 200 pixels past the fitted molecule onto nothing but
the ground: the page's own foot of 64 pixels sat under a layout already
fitted to the window, and a screen-reader legend at the foot of the
settings column was placed below the window. The Viewer has no foot, and
text kept for screen readers sits at its column's top corner.

### The window no longer scrolls past its columns

**Fixed:** on the Viewer the whole window scrolled on past the page by
about 200 pixels, onto nothing but the ground: a screen-reader legend at
the foot of the settings column was placed outside the column. Each
column now holds what is in it, and on a desk the window itself does not
scroll.

### The active study is a part of the sidebar, and a column shown over the page has one button

**The active study is no longer a box in the sidebar, and its menu no
longer lists the newest studies a second time** (Recent, above it, does);
the menu opens All studies, another folder, and the study's own settings.
**Recent is a row with its own line icon**, as New study and the Agent
are. **A folded column shown over the page has one button**, the one that
keeps it: the sidebar showed its own fold button beside it, pointing the
other way. **A click anywhere in a column shown over the page keeps it**,
where nothing of its own is under the pointer, as its button does.

### An entry typed into the builder is fetched once, and read only whole

**Fixed:** the builder's preview and its estimate ask for a structure
together as its identifier is typed, and each found it missing from the
cache and fetched it from RCSB (5O3L twice in a second); the second could
read the first's file half written, since it was written where it is
read. One fetch of an entry runs at a time, into a file beside it that is
moved into place whole.

### The Agent opens beside any page, and its suggestions send

**⌘J (Ctrl+J), or the button beside Agent in the sidebar, opens the Agent
beside whatever page is open**, in the side panel's place, the page left as
it was; the same keys close it. It is the Agent page's own conversation,
moved there and back, so a thread begun on the page goes on beside another
page and the reverse, and **Open as a page** takes it to its page. Asking
about the RMSD on the Analysis page took the Analysis page away. **A
suggestion is sent as it is pressed**; it was written into the box and left
there, so a question asked by a press read as not asked.

### The sidebar begins with New study and the Agent, and folds to a strip

**New study and the Agent come first, at the top, and stay there** as the
rest of the sidebar scrolls; then **Recent**, the workspace's newest
studies with the open one marked (folded, it stays folded); **All
studies**; the **active study**, its system large, where it stands, and
its folder by name, shortened in the middle to fit and copied on a click;
and its pages. The Agent was under New study, though it also answers
about the open study, fixes it, runs it again and compares it. The study
menu no longer prints the folder's whole path, wrapped. **Folded, the
sidebar is a strip of its icons under the lab's mark**, rather than
nothing and a tab at the window's edge: the icons are used as they are,
and pointing at the mark shows the whole sidebar over the page. On a phone
the bar across the top carries the study, New study, the Agent and All
studies, with the pages under it.

### The Log says what happened, and folds each explanation behind its line

**Each stage's explanation and its citation are folded behind the line
they explain**, under a **why** mark that opens them, and stay open as the
Log is drawn again; under the **why** filter they stand open, and a
refusal or a qualification is never folded. They were printed in full,
so the narration of a short run was about 420 pixels of prose for each
line of what happened. The narration is in the text face, its times in the
fixed-width one. The panel opens by itself only while a study runs.

### The interface brings its fonts, and keeps the fixed-width one for numbers

**Inter and JetBrains Mono ship with the package** (Latin and Greek, about
115 KB, SIL Open Font License 1.1, under `gui/static/fonts` with their
licence texts) and are served with the GUI, so the page reads the same on
any machine, a cluster's login node included; the standalone dashboard
carries them in the page. The stylesheet named both and shipped neither,
so the page read in whatever the machine had. **The fixed-width face is
for numbers, paths and code:** the labels over the Overview's figures, the
settings menu's words, the Log's filters, the analyses' status chips and
the builder's labels are in the text face. The package's licence
expression is `MIT AND Apache-2.0 AND ISC AND 0BSD AND OFL-1.1`, in
`pyproject.toml` and the conda recipe.

### Themes are System, Light and Dark, with one cyan accent

**The settings menu offers System, Light and Dark** in place of Graphite,
Ink and Paper. System, the default, follows the computer as it changes;
Light and Dark are kept once chosen, and a scheme chosen before keeps its
look under its new name (Graphite and Ink are Dark, Paper is Light). Dark
is a neutral ground, the lab website's #1c1c1d with cards #212529, where the
old one was #050505 under cyan and violet glows that read as green; the
glows are gone from both schemes. One accent, cyan: #2698ba in Dark (a step
lighter for words, #33a6c8, at 4.5:1 or more on its cards and menus) and
#1b7590 in Light, at 4.5:1 on each of its grounds. The scheme is set before
the page is first drawn, so a light computer's page no longer opens dark.
The standalone dashboard offers the same three.

### Each analysis is named in sentence case

**The Analysis page, its index and the standalone dashboard
name each analysis in sentence case** ("Radius of gyration", "Hydrogen
bonds", "Solvent accessible surface area"), as the Overview and the rest of
the page name things; the acronyms keep their capitals. Each section's
anchor, made from its name in lower case, is the one it was, so a link to
a section still opens it.

### The Report page prints the report, all of it

**Printed from the browser, the Report page is the report alone, at its
full length, in black on white**, whatever the theme: no sidebar, Log,
buttons or notices, and no section split from its heading or figure. A
page printed came out as one sheet, the sidebar beside the first screen of
the report, then blank sheets, since each column of the window scrolls on
its own. Where the report phase wrote no PDF (no WeasyPrint), the page
offers **Print or save as PDF**, which opens the browser's print dialog,
where the report can be saved as a PDF.

### The Overview's table says each mean with its error, as the Analysis page does

**The Overview's table of the study's main means reads the record the
Analysis page reads**: each mean after equilibration with its standard
error, the independent samples behind it, and Determined or Not determined
(with why, on pointing). It gave the mean and the standard deviation over
the frames ("RMSD 0.0988, std. dev. 0.0095") where the Analysis page gave
"0.0988 ± 0.0017 nm", so the same page read two errors for one mean. RMSF,
one value per residue, is said over its residues with their range and no
error. The frame and atom counts, which the cards above give, left the
table. The standalone dashboard's table is the same.

### How long a study ran is said by its production

**The Overview, its cards, the standalone dashboard and the Agent say a
study's production**, which the analyses average, with its equilibration
beside it ("100 ps, after 10 ps of equilibration (5 ps NVT, 5 ps NPT)"); a
running study says how far production has run of what is planned, and,
before it, that it is equilibrating and how far. Lengths under a nanosecond
are said in picoseconds. The health card said "Simulation time 0.11 ns",
equilibration included, above a card saying "0.1 ns". The run keeps each
stage's planned steps in its live record (`nvt_steps_planned`,
`npt_steps_planned`, `production_steps_planned`); a study recorded before
says its own total, as such. A study carried on in pieces says their
production together, "in 3 pieces"; a run that stopped says how far it got,
and one that recorded nothing says its plan as planned. The Viewer's live
frame gives its time in production, or in equilibration, and says which.

**Fixed:** the Overview's Wall time card counted from the first phase's
start to the last phase's finish, so a run of 18 minutes analysed again
that evening read 2h 57m; it adds the phases' own times, a study's pieces
included, and the health card's Wall time says the same once the run has
stopped.

### A phone keeps its navigation on the Viewer, and the Analysis table fits

**Fixed:** on a phone, opening the Viewer took away the bar of pages across
the top and left an empty band about 200 pixels high: the Viewer folds the
sidebar, which on a phone is that bar. It stays now. And the Analysis
page's table of what was determined ran past the screen's edge, its status
out of sight, with the heading's buttons pushing the page sideways: below
600 pixels each analysis is a row of its own, with what the columns said,
and the buttons wrap.

### The B-factor comparison of a structure numbered with insertion codes

**The comparison with B-factors is plotted for one chain numbered with
insertion codes**, each residue at its own place and ticked with its number
and code. Its table has no chain column there, and the figure grouped by
one, so a study of trypsin (3PTB, 184 beside 184A) recorded the analysis as
an error, `'chain'`, with no figure.

### The times of several strided files, after the analysis

**The GUI's axes give strided frames of several files the times they were
written**, as the loader does: the analysis manifest keeps each analysed
frame's time where several files were loaded at a stride
(`frame_times_ps`), and the Analysis page's series, the convergence view
and the results table read it. They assumed even spacing, so two files of
five frames at stride 2, written every 10 ps, read 10 to 110 ps where the
frames were written at 10 to 100.

### A capped chain's ends

**A capped peptide's end-to-end distance runs between its first and last
alpha carbons**: the ends are the first and last residues holding the named
atom. With the NHE and NH2 caps counted as protein, a peptide ending in one
had the cap as its last residue, with no alpha carbon, and the analysis
refused it; an ACE or NME cap was refused before.

### The Analysis page read as a whole

**The Analysis page opens with what the analyses determined**: one table
of every analysis, under what it studies, with the mean it recorded over
its equilibrated frames to the place its error allows (and every other
quantity it recorded a mean of: helix and strand fractions, hydrophobic
and polar SASA, the shape descriptors), the frames it rests on and from
when, its independent samples, and **Determined** or **Not determined**,
which opens to say why; a failed analysis gives its reason, and the table
downloads as CSV. Each number is the analysis's own record, the one the
report gives (`GET /api/analysis-overview`), the run's own temperature,
density, energies and volume among them, first. What a study found, and which
of it holds, had to be read from every card's caption in turn, and a mean
too short to determine looked, at a glance, like any other.

**An index of the sections by what they study, and a filter** (Find an
analysis), above the figures; each card links the data its figure is
plotted from.

**Convergence, under any series over time**: the running mean of its
equilibrated frames with its error beside the recorded mean, the standard
error by block length (Flyvbjerg and Petersen), the autocorrelation with
its integrated correlation time, and the distribution of the frames
averaged beside those left out, computed by the estimator the recorded
error comes from (`statistics.convergence_of`, `GET /api/convergence`) and
said in a paragraph. The mean and error it states are the record's: an
error the analysis withheld (a chain reaching its own periodic image, a
molecule broken across the box) is withheld here too, with no band drawn.
Where the recorded mean began where a study's replicas equilibrate
together, it says so rather than show a second start.

**Fixed:** a series about a large value (Total SASA of 91 nm² varying by
0.3) was plotted from zero and read as a flat line; zero is on the axis
only where the values reach towards it. A card no longer repeats its
section's name as a status.

### Every analysis has its own section

**Every analysis has its own section on the Analysis page and in the
report's dashboard, ordered by what it studies**: the run's ensemble, the
protein's structure and stability, its flexibility, its secondary structure
and backbone, its contacts and solvent, the states it visited, a ligand, a
bilayer and a free energy. Twelve of the thirty analyses were missing from
the list of sections, so their figures fell together under one "Other":
end-to-end distance beside lipid order, a radial distribution beside the
B-factors. The list is one table (`report_dashboard.ANALYSIS_THEMES`) that a
test keeps every registered analysis in.

### One start for RMSF, clustering and the projections

**RMSF takes `start` as clustering and dimred take it**: a time in ns, `0`
for every frame, or `equilibrated`, its default, found on the RMSD of the
fitted atoms by one rule (`analysis/starting_frame.py`), and what it left
out is recorded as `findings["frames"]`, as for the others.

### Mass density across the bilayer

**`bilayer_thickness` writes the mass density of each part of the system along the normal beside the thickness:** lipid heads, lipid hydrocarbon chains, water, protein and ions, in g/cm3, in 0.1 nm slabs centred on the bilayer centre in every frame and averaged over the frames analysed (`density_profile.dat`, `density_profile.png`). The density of a slab is its mass summed over frames over its volume summed over frames, `rho(z) = sum_f m_f(z) / sum_f A_f w_f(z)`, with each row's width inside the box written beside it so the density times the width, summed and times the box's area, is the component's mass. On OpenMM's POPC patch the water is 1.0 g/cm3 in bulk and none within 0.3 nm of the centre, and the heads peak 1.8 nm out, half of D_PP. Nothing computed before changes.

### Each leaflet's area per lipid

**`area_per_lipid` gives each leaflet's own area per lipid, `A / N_upper` and `A / N_lower`, beside the bilayer's `2 A / (N_upper + N_lower)`**, with `A` the box's area in xy less the protein's cross section and the leaflets counted every frame. In an asymmetric bilayer the leaflets share one area, so the one with fewer lipids is the more stretched, and the bilayer's value is neither: OpenMM's DMPC patch with eight lipids taken from the upper leaflet reads 0.664 nm2 for the bilayer, 0.711 for the upper leaflet and 0.622 for the lower. `area_per_lipid.dat` now has three columns, upper, lower and the bilayer's, the bilayer's last so every reader that takes the last column (the dashboard, the comparison of runs, reweighting) reads what it read before; the findings carry both leaflets' means (`per_leaflet`) and, where the counts differ, say so (`asymmetric`). The figure adds both leaflets' series when they differ. Results change: the data file gains two columns; the bilayer's area per lipid is unchanged.

### A sterol changing leaflet is not a damaged bilayer

**The warning that flip-flop takes hours counts only phospholipids; sterols changing leaflet get a note of their own.** It counted every head, so a cholesterol moving to the other leaflet, which it does in microseconds or faster, was reported as a bilayer that had come apart. Now `leaflet_changes` gives the range of phospholipids in the upper leaflet, and `sterol_leaflet_changes` says that sterols (and other lipids without a phosphate) changing leaflet is expected in a long run. Results change: findings only.

### A Lipid21 bilayer from a PDB without bonds

**`lipid_order` joins a Lipid17 or Lipid21 lipid's head and tail residues by covalent distance when the topology records no bonds between lipid residues.** They were joined only through the topology's bonds, and a PDB written without CONECT records has none, so each tail stood alone with no carbonyl to start a chain from and the analysis refused with "No acyl chain was found". Neighbouring split-lipid residues are now joined where a heavy atom of one lies within covalent distance of the other's, at the nearest periodic image. Results change: such bilayers now get an order profile, the same as with bonds.

### Chain order of a trajectory wrapped atom by atom

**Each C-H bond is brought to its nearest periodic image in all three box directions, triclinic cells included, before its angle to the normal is taken.** Only z was corrected, so a trajectory written with every atom wrapped into the box (as GROMACS writes one by default) split the bonds of lipids crossing the x and y faces, each of which counted as a bond nearly in the plane: OpenMM's DMPC patch wrapped this way read sn-1 C2 -0.243 against -0.233 and the chain ends up to 0.015 more ordered than they are. The bond is now taken in the cell's fractional coordinates, `f = d B^-1`, `f -= round(f)`, `d = f B`. Results change: S_CD of trajectories saved with atoms wrapped one by one, by up to 0.015.

### The chain order checks the normal

**`lipid_order` refuses a bilayer whose phosphates do not form two layers normal to z, as the area per lipid and the thickness do.** S_CD is the C-H bonds' angle to z, and the order analysis never checked that z was the normal: OpenMM's DMPC patch with x and z swapped gave an sn-1 C2 of +0.128 against the true -0.233, a profile of the wrong sign, with nothing refused. Results change: none for a bilayer in the xy plane; one on its side is now refused.

### Water is water whatever it is called

**The bilayer analyses read a residue as water by its name, by MDTraj's test, or by being one oxygen and two hydrogens with any massless sites.** The name list lacked OPC, TIP3P, TP3, SPCE, TIP4P and others, and water under those names was read as protein: on OpenMM's POPC patch with its water renamed OPC, the water among the head groups gave a "protein" cross section of 0.16 nm2 and an area per lipid of 0.663 against 0.666 nm2, and the error grows with water that reaches further into a thinner or more disordered bilayer. Results change: systems whose water is not named HOH, WAT, SOL, TIP3 or SPC lose a protein correction that was water, and a bilayer with no protein in it is again its box per lipid.

### Every lipid name is a lipid

**A residue is a lipid when OpenMM has a lipid template of its name: CHARMM36's, as CHARMM-GUI writes them, and AMBER Lipid17's and Lipid21's.** The list kept by hand held about forty names, and every other lipid was counted as protein: with a third of a POPC bilayer renamed DSPE, PLPC, SOPE, DLPG or DAPC, the area per lipid read 10% large and the findings said a protein took 27% of the box. The names are now read from OpenMM's force field files where OpenMM is installed (295 templates, from DSPE to the cardiolipins, ceramides and phytosterols), and otherwise from a copy of that list kept in `lipids.py`, so an install without OpenMM reads the same names; a test checks the copy holds every template OpenMM ships. Lipid21's stearoyl (SA), docosahexaenoyl (DHA), arachidonoyl (AR) and lauroyl (LAL) tails are tails, and its PGS, PH- and SPM heads are heads. A ceramide's head is its hydroxyl oxygen, as a sterol's is. When a residue read as protein has a phosphorus among the lipid heads, the findings say so (`unread_lipids`). The default bilayer of `membrane_depth`, the membrane barostat and the crash diagnosis read the same names. Results change: mixed bilayers with lipids outside the old list get the right area per lipid and thickness, and lose a protein correction that was never there.

### A Lipid21 bilayer has its heads

**The bilayer analyses find each lipid's phosphorus by its element, not by the name P.** AMBER's Lipid17 and Lipid21 name it P31, so on a Lipid21 POPC bilayer no head was found: the area per lipid was infinite with status ok, and the thickness was refused as having no phosphate. Where a lipid has several (a cardiolipin, a phosphoinositide) the one named P is taken, else the first. `area_per_lipid` now refuses a bilayer in which no head atom is found, rather than dividing by zero. Results change: Lipid21 and Lipid17 bilayers get an area per lipid and a thickness (0.666 nm2 and 3.66 nm on OpenMM's POPC patch split as Lipid21 writes it, as for the patch itself).

### How a series converged, in one call

**`statistics.convergence_of(values, times=None)` returns what a convergence view plots, from the estimators the recorded mean uses, as plain lists ready for JSON.** It gives the equilibration start `summarise` chooses with its mean and error; the running mean of the equilibrated part at about 50 points, each with the error the package would record had the run ended there (`summarise`'s own rule, from the same start), withheld where it would be, the last point the record itself; Flyvbjerg-Petersen block averaging with each error's own uncertainty, SE / sqrt(2(n_b - 1)), with no plateau named (the first agreement of the blocks read the error 14 to 19% low); the autocorrelation to its first zero or a quarter of the series, with tau_int = (g - 1) / 2 in frames and time; and Freedman-Diaconis histograms of the kept and discarded values, at most 60 bins. Fewer than ten finite values give a reason and no numbers. The correlations of every candidate start and prefix come from one Fourier pass, so a million values take about half a second of processor time, a second and a half where a transient is discarded. `summarise` was split into pieces this shares, and gives the same records as before.

### A constant-volume run's volume is said as fixed

**The thermodynamics record gives a constant-volume run's box volume as the value the ensemble held, with that reason, as it already did for the density.** Read as a series, a volume that never changes is one observation however long the run, so it was refused as "not long against its own correlation time" with a longer run named as the remedy, which would never have changed it. Results change: `volume` in an NVT run's thermodynamics record now carries `value` and a reason in place of the refusal and its equilibration fields.

### The PMF figure marks the minimum the summary gives

**The potential of mean force figure marks its minimum inside the range the umbrella windows covered, where the summary already took it.** The figure took the lowest bin over the whole grid, which runs past the last window into bins few samples reached: on a profile whose well was at 0.5 nm inside a covered 0.35 to 1.6 nm, it marked 2.2 nm. Results change: PMF figures of studies whose grid extends past the windows may mark a different minimum; the recorded summary is unchanged.

### A missing value no longer makes the frames independent

**The statistical inefficiency, the error of a mean, the resolution check, equilibration detection and the bootstrap block length all leave values that are not finite out before they read a correlation.** One NaN made every autocorrelation NaN, and `max(1.0, nan)` is 1.0: an AR(1) series whose inefficiency was 41 read 1, and the bootstrap block built on it was 2 frames instead of 83, so a free energy's error bar from it came out 0.032 against 0.131. `summarise` already dropped such values; these functions are also called directly, by the bootstrap and the reweighting among others. Results change: series with a missing value now get the inefficiency and error their finite values support.

### One way to weight a metadynamics run

**`fastmdxplora.analysis.reweight` no longer offers a `weights_for_run` of its own; `reweighted_averages.weights_for_run` is the one way the package weights a run's frames.** The removed function applied neither the Tiwary-Parrinello c(t) offset nor undid PLUMED's gamma/(gamma - 1) factor on stored hill heights: on a well-tempered run it read P(x < 0) as 0.965 against an exact 0.893. Nothing in the package called it, but it was documented and importable. The positional `reweight.read_colvar` it alone used is removed too, and the module's description, which said only the converged-bias form was implemented, now says where c(t) is applied.

### A reweighted mean says how many independent samples it rests on

**Each reweighted mean now carries a standard error, and the report gives the independent samples it rests on beside Kish's count, which is named for what it is: weight-concentration effective frames.** Kish's (sum w)^2 / sum w^2 was printed as the frames an average rested on, but it counts every frame as independent: on a well-tempered metadynamics run with a bias factor of 8 it read 2445 of 6000 frames while the collective variable decorrelated once every 91, about 27 independent samples. The record now has `independent_samples` (Kish's count divided by the statistical inefficiency of the collective variable, and per quantity the larger of that and the quantity's own) and `cv_statistical_inefficiency`, and each quantity a `reweighted_standard_error` from the paired block bootstrap over values and weights in blocks of twice that inefficiency. The error is withheld, with `not_a_measurement` and its `refusal` code, below 10 independent samples or where the run is shorter than 25 inefficiencies. `effective_sample_size` keeps its name and value. Results change: reweighted tables now show a ± where an error is supported and say why where it is not, and a run with few independent samples is cautioned even when its weights are evenly spread.

### The live temperature counts only particles with mass

**The temperature shown while a run is going counts the degrees of freedom of particles with mass only, as OpenMM's StateDataReporter does.** The massless M site of a four-point water was counted as three degrees of freedom: a TIP4P-Ew box at 300 K read 197.5 K against OpenMM's 296.4 K, and the GUI's telemetry flagged it as far from its target. A constraint between two massless particles is not counted either, and the count is made once per simulation rather than at every sample. Results change: live telemetry of runs with virtual sites (TIP4P-Ew, TIP5P, OPC) now reads the true temperature; the recorded state data, written by OpenMM, was always right.

### A joined run is pooled only from segments that resolve their correlation

**A joined run's pooled mean is withheld while any contributing segment has not resolved its own correlation time, and the drift test can no longer be switched off by a segment without an error.** A segment whose error had been withheld was pooled anyway, and its NaN error made the heterogeneity NaN, which no comparison passes: on joined AR(1) runs with g = 200 in ten segments of 400 frames, a ramp of four standard deviations was pooled 50 times in 50, and the pooled error held the truth 21% of the time. Now the drift test runs on the segments whose errors can be read, a heterogeneity that is not a finite number counts as disagreement, and the pooled mean is then withheld as `analysis.sampling.correlation_unresolved` if any segment is unresolved. The report's convergence table reads the same function, so it shows no pooled error for such a run. Results change: joined runs whose segments are short against their correlation time no longer report a pooled mean (about a third of runs with g = 5 in segments of 400 frames).

### One set of water residue names

**`water_sites` now finds water under every residue name MDTraj's `water` takes, and the names live in one set, `analysis/water_names.py`, for every module to use.** It kept six names (HOH, WAT, TIP, TIP3, SOL, H2O), so a run whose water was written TIP4, TIP2, OH2, HHO or OHH was refused as holding no water, and the Viewer's water map, which read the same list, found none. The set is MDTraj's eleven names with TIP5, TIP3P, SPC, T3P, T4P, T5P and DOD. Results change: water sites are found on systems whose water uses those names.

### Each hydrogen-bond count says which criterion it is

**`hbonds`, `pl_hbonds` and `pl_interactions` now record their hydrogen-bond criterion in `options.json` and name it on their axes.** The three use different criteria and count different bonds: `hbonds` Baker-Hubbard (H...A under 2.5 A), `pl_hbonds` Wernet-Nilsson, `pl_interactions` a donor to acceptor distance under 3.5 A, so an O-H...O 3.3 A apart at 180 degrees was a bond in `pl_interactions` and not in `pl_hbonds`, with nothing in either output to say why. The interactions rule's documentation credited its 3.5 A to Baker and Hubbard, whose criterion is the 2.5 A hydrogen distance; it now cites McDonald and Thornton. No count changes; the `hbonds` axis reads "Hydrogen bonds (Baker-Hubbard)" and the `pl_hbonds` axis "Protein-ligand H-bonds (Wernet-Nilsson)".

### `coordination_number` in seconds

**`coordination_number` now finds the shell candidates with one neighbour search over the trajectory and counts each atom's neighbours among them, with the same counts as before.** It searched once per atom of `selection_a` per frame and sliced the trajectory each time, so 188 protein oxygens against the water took 80 s for two frames of a solvated 1BHL, about 11 hours per thousand frames; it now takes 0.5 s for those two frames and 3.3 s for all forty. The counts are identical to the per-atom search on that trajectory and in a test on cubic and triclinic boxes with overlapping selections. Results do not change.

### `pl_contacts` is a heavy-atom contact

**`pl_contacts` now counts a residue as touching the ligand when one of its heavy atoms is within the cutoff of a ligand heavy atom, as its documentation and its 0.4 nm threshold say.** It used every atom, hydrogens included, so a leucine whose nearest carbon was 0.48 nm from the ligand was in contact because two hydrogens pointing at each other were 0.22 nm apart. A test now also holds the residue names `protein` now covers: seven residues around a ligand, five named as AMBER writes them (HIE, HID, HSP, CYX, ASH), give seven contacts. Results change: per-frame contact counts and per-residue contact frequencies fall where hydrogens alone brought a residue within the cutoff.

### `sidechain_only` keeps bonds involving a side chain

**`hbonds` with `sidechain_only: true` now counts every bond whose donor or acceptor heavy atom is in a side chain, as its documentation says.** It passed the option to MDTraj, which keeps a bond only when donor, hydrogen and acceptor are all side-chain atoms, so a serine OG-H donating to a backbone carbonyl was dropped: on a solvated 1BHL run it reported 16.1 bonds a frame where 40.3 involve a side chain. The bonds are now found over the whole selection and filtered on the donor or the acceptor, for Baker-Hubbard and Wernet-Nilsson alike. Results change: side-chain hydrogen-bond counts rise to include side chain to backbone bonds.

### Halogen bonds check the acceptor side

**A halogen bond in `pl_interactions` now also needs the angle X...A-R at the acceptor, with R a heavy atom bonded to it, between 80 and 140 degrees (ProLIF's window, after Auffinger et al. 2004), a new `acceptor_angle_deg` setting of the rule.** Only the C-X...A angle at the halogen was checked, so a chlorine 0.32 nm beyond a backbone carbonyl oxygen on the line of its C=O bond, X...O=C at 180 degrees, was reported as a halogen bond. Results change: halogen contacts that approach an acceptor along its bond axis are no longer reported.

### Water bridges are PLIP's

**A water bridge in `pl_interactions` is now PLIP's first-degree bridge: a water 2.5 to 4.1 A from an acceptor on one side and from a donor on the other, the donor's D-H pointing at it (above 100 degrees at the H), and the angle at the water between the acceptor and that H between 71 and 140 degrees.** The rule was labelled PLIP's but took any two polar atoms and the angle between them at the water oxygen, with no donor hydrogen and no pairing, so two acceptors either side of a water bridged and an amide N whose hydrogen pointed away from the water bridged a ligand carbonyl. It also computed the distance from every water oxygen to every polar atom in every frame, 3.77 million pairs a frame on a solvated 1BHL; only the waters within reach of the ligand are examined now, which took one serine's five frames from 3.6 s and 0.48 GB to 0.9 s and 0.29 GB. On eight residues of that trajectory the bridges agree with an independent transcription of PLIP's loop, 6 of 6. Results change: water bridges without a donor hydrogen pointing at the water are no longer reported.

### Occupancy errors from the statistical inefficiency

**The `standard_error` of each interaction's occupancy is now `sqrt(p(1-p) g / N)`, with `g` the statistical inefficiency of its present-or-absent series over `N` frames.** It was `sqrt(p(1-p)/episodes)`, too large by `1/sqrt(2p(1-p))`, at least 1.41 times: on a two-state contact with known rates it was 1.4 to 2.4 times the spread of the occupancy over 120 independent replicas, where the new error is 0.86 to 0.99 of it for contacts fast against the run. The inefficiency is the package's own (`statistics.statistical_inefficiency`), as every other error the analyses report uses, and the error is withheld where every mean's would be: a contact that formed fewer than twice, or whose frames hold fewer than 25 independent samples while its presence is correlated (given there, it read 0.72 to 0.76 of the spread). Results change: occupancy error bars in `pl_interactions.dat` and its figure shrink, by about a third for a contact present half the time and by more for rarer or more persistent ones.

### A hydrogen bond keeps its direction

**`pl_interactions` now names each hydrogen bond by its donor, `hydrogen_bond_ligand_donor` or `hydrogen_bond_protein_donor`, in the `kind` column of its tables and of `pl_interactions_frames.json`.** Both directions were the kind `hydrogen_bond` and were keyed by the two heavy atoms, so a ligand O-H donating to a serine OG in one frame and the serine OG-H donating back in the next were one row at occupancy 1.0 with one episode, where each direction held for half the run. The Viewer colours both as a hydrogen bond, the ligand panel counts both, and the cross-tool comparison takes the larger as a bound on their union. Results change: hydrogen-bond rows split by direction, and a bond that reversed now shows the occupancy of each direction.

### Metal coordination looks at the ions

**`pl_interactions` now finds a ligand donor coordinating a metal ion.** The rule was given the ligand and the protein selection, and an ion is its own residue in neither, so it had no metal to find: a zinc 0.20 nm from a ligand oxygen and from a histidine NE2 gave no metal coordination on any run. Every single-atom residue of a metal element is now passed as the metal side beside the protein. Results change: studies with a metal ion in the site now report its coordination by the ligand.

### A ligand group is charged only when it carries a charge

**`pl_interactions` now takes a ligand group as charged only where its atoms carry a net formal charge of that sign.** Charged groups were found by pattern and by single formal charges, so neutral cyanoguanidine (the cimetidine core) and an acylguanidine were cations, a nitro group was both a cation and an anion, and nitromethane between an aspartate and a lysine formed a salt bridge to each, at 0.36 and 0.34 nm. A pattern match now needs a nonzero net charge of its sign, and a formal charge on an atom bonded to an opposite charge (nitro, N-oxide, azide) is left out. Results change: salt bridges and cation-pi contacts from nitro groups, N-oxides and neutral guanidine analogues are no longer reported.

### Hydrogen and halogen bond acceptors have a lone pair

**`pl_interactions` and the chain-contacts view now count an atom as an acceptor only where it has a lone pair free to take the bond.** Every nitrogen, oxygen and sulphur was an acceptor, so a ligand NH3+ aimed at a lysine NZ with three hydrogens was reported as a hydrogen bond at 0.30 nm and 180 degrees between two cations, a C-Cl aimed at the same NZ was a halogen bond, and on a solvated 1BHL trajectory 28 of 2105 side-chain hydrogen-bond frames had a protonated nitrogen (mostly Asn ND2 and backbone N) as acceptor. Oxygens, amine and pyridine-type nitrogens, Met SD and a Cys SG without its hydrogen accept; four-bonded and charged nitrogens, the backbone N, Asn ND2, Gln NE2, Trp NE1, the arginine nitrogens and amide, aniline and pyrrole nitrogens do not. Results change: hydrogen bonds and halogen bonds to those nitrogens are no longer reported.

### A ligand file is read onto the right atoms

**An SDF given for the ligand, or written by setup, is now matched to the trajectory by its graph of elements and bonds and used only where it is this ligand.** It was checked by atom count and mapped by position, so an acetate SDF listing C, H, H, H, C, O, O against a trajectory written C, C, O, O, H, H, H put the carboxylate's charge on two methyl hydrogens and lost the salt bridge to an arginine 0.44 nm away. The match now decides which file atom is which trajectory atom; where the topology has no bonds for the ligand the elements must agree in order, and a file that fails either test falls through to the next route. The Chemical Component Dictionary route is removed: it called the setup phase's fetch without the entry, chain and residue number it needs, so it failed on every run and the failure was swallowed. Results change: ligands whose chemistry file lists atoms in a different order from the trajectory now get their donors, charges and rings on the right atoms.

### Protein charges from the protonation, not the residue name

**A side chain's charge in `pl_interactions` and the chain-contacts view now follows the hydrogens the setup phase placed.** OpenMM and PDBFixer write every protonation variant under its parent's name, and the charge was read from the name: a histidine with HD1 and HE2 (written HIS) formed no salt bridge, a lysine with two hydrogens on NZ (written LYS) formed one at 0.43 nm from an acetate, and an aspartate carrying HD2 was an anion. A histidine is now a cation only with both HD1 and HE2, an aspartate or glutamate an anion only with no hydrogen on its carboxylate, a lysine a cation only with HZ1 to HZ3, and an arginine a cation unless a guanidinium hydrogen is missing; a residue with no hydrogens falls back to its name. Results change: salt bridges and cation-pi contacts on systems prepared by OpenMM gain every doubly protonated histidine and lose neutral lysines and protonated acids.

### Relative and polar surface

**Per-residue SASA now gives each residue's surface as a fraction of its theoretical maximum, and a total run splits the surface into hydrophobic and polar.** An area alone does not say how exposed a residue is (0.5 nm² is about a sixth of a tryptophan's maximum and nearly all of a glycine's), and the total alone does not say whether a change is in exposed hydrophobic or polar surface. Both per-residue summaries gain `mean_relative_sasa`, the mean area over the theoretical maximum of Tien et al. 2013 (PLoS ONE 8, e80635), with the table of maxima in the code; a `total` run writes `sasa_polar_split.csv`, carbon and sulfur atoms' area as hydrophobic and nitrogen and oxygen atoms' as polar, each hydrogen with the atom it is bonded to, and records the mean of each after equilibration. Existing columns are unchanged.

### Secondary structure as fractions

**Secondary structure now writes how much of the run each residue spent in helix, strand and coil, and how much of the protein is in each class in every frame.** It wrote the DSSP code of every residue in every frame and a heatmap of them, so a helix content or a residue's strand propensity had to be counted from the matrix by hand. `ss_fractions_per_residue.csv` and `ss_fractions.csv` are written beside `ss.dat`, with helix as DSSP H, G and I, strand as E and B, and coil as every other code, the grouping MDTraj's simplified alphabet uses. The helix and strand fractions over time are given a mean after equilibration with its standard error under `helix_fraction` and `strand_fraction` in the findings, by the same statistics as every other series.

### SASA beside a bound ligand

**SASA on a complex now says that the surface reported is the protein's without the ligand, and `with_ligand: true` gives the surface with the ligand in place.** The selection is the protein by default, so the residues lining a pocket read as exposed: in trypsin with benzamidine bound, SER190 reads 0.110 nm² rather than the 0.001 nm² it has with the ligand present, with nothing in the record to say which. Where the study has a ligand the findings now say the surface is the apo surface in the bound conformation. The new option `with_ligand` runs Shrake-Rupley on the selection and the ligand together and reports the selection's atoms, summed by residue; it needs `ligand_resname`, which the analysis phase supplies. Results are unchanged unless `with_ligand` is set.

### Pairs for g(r) on a solvated protein

**The pairs a g(r) is computed from are chosen in under a second for a protein against every water oxygen.** Every pair was built as a Python tuple before 400,000 were drawn from them, so the default protein against water oxygens on a solvated 3,000-atom protein in 10,000 waters listed 3e7 pairs, about 25 s and gigabytes before the first distance. The positions are now drawn from the same generator with the same seed and turned into pairs arithmetically, leaving out the one i == j pair of each atom in both selections, so the pairs are exactly those the full list gave; below the limit every pair is used, as before. The subsampling note now counts the pairs available without those i == j pairs. Results are unchanged.

### Mean SASA bars by residue

**The per-residue mean SASA figure of a single chain has one bar for each residue, labelled with its number and insertion code.** The bars stood at the residue number, so trypsin's 184A and 184 (and 188A, 221A) were plotted at the same x and the taller hid the other. Bars now stand at their position in the table, with the residue labels on the axis. The data files are unchanged.

### One spread for per-residue SASA

**The spread of each residue's surface area is the sample standard deviation wherever it is written.** `average_residue` divided by the number of frames and the `sasa_average_per_residue.csv` beside a `residue` run by one less, both under `std_sasa_nm2`, so on five frames of trypsin the second read 11.8 per cent higher (sqrt(5/4)) for every residue. Both now divide by n - 1, and a single frame gives no spread rather than zero. Results change: `std_sasa_nm2` from `average_residue` rises by a factor sqrt(n/(n-1)), which is under 0.5 per cent on a run of a hundred frames.

### Dihedrals without phi and psi

**A dihedrals run asked for omega alone, or any set without both phi and psi, now completes with a histogram of each angle computed.** The figure read the phi and psi columns whatever had been asked for, so `angles: [omega]` computed every omega and then failed with no figure and no data file. The Ramachandran plot is made only when both phi and psi are computed, and the `angles` chosen are now written to `options.json`, where they were missing; an empty choice is refused at construction.

### Dihedrals across a chain break

**A phi, psi or omega is no longer computed between residues that are not joined.** MDTraj pairs consecutive residues of a chain by index without checking the peptide bond, so on trypsin with residues 50 to 54 deleted residue 55 read a phi of -61.8 and an omega of -110.4 degrees through a C49-N55 distance of 1.68 nm. A torsion is now left out when its C(i-1) and N(i) have no bond in the topology (where the topology records peptide bonds) or are more than 0.2 nm apart in the first frame; how many were left out per angle, and the residues after each break, are recorded under `chain_breaks` in the findings. Results change: on a structure with a missing loop, the residues either side of the gap lose their rows in `dihedrals.dat` and their points on the Ramachandran plot.

### Order parameters of a second chain

**The N-terminal NH3+ of every chain is left out of the N-H order parameters, not only the first chain's.** Only the topology's first residue was excluded, and OpenMM names the three terminal hydrogens H, H2 and H3, so on haemoglobin (1HHO) chain B's VAL1 was counted as an amide through the one named H. A residue is now left out when it is first in its chain, when its nitrogen carries H2 or H3 (or AMBER's H1 to H3, CHARMM's HT1 to HT3), or when the topology records peptide bonds and it has none to the residue before it. Results change: on a structure of several chains, each later chain loses one row, its first residue, and the mean S2 no longer includes it.

### A free-energy landscape on PC 1 and PC 2

**`dimred` with PCA now writes the free-energy landscape over the first two principal components, as data and a figure.** G = -kT ln P, with P the histogram over `landscape_bins` bins each way (40 by default) normalised over the bin area, bins no frame visited left empty rather than infinite, and the lowest bin set to zero. It is in kJ/mol at the production temperature the study recorded in `simulation/simulation_parameters.json`, read where the reweighting reads it; where none is recorded it is -ln P in units of kT, and the record and the colour bar say so rather than assume a temperature. On a biased run the record says it is the landscape of the biased ensemble. Written as `dimred_pca_landscape.npz` (free energy, bin edges in nm, density, counts, unit, temperature) and `dimred_pca_landscape.png`. Results do not change.

### Each cluster's representative, and the RMSD map

**`cluster` now writes each cluster's medoid as a structure, a table of the clusters' shares, and the frame-to-frame RMSD it clustered on.** The RMSD matrix was computed and kept only for the dendrogram, and which structure a cluster is had to be found frame by frame. Now, for each method, `cluster_<method>_populations.csv` gives every cluster's frames, its fraction of the frames clustered, and its medoid (the member with the least summed RMSD to the others, in the distances the clustering used) with its frame and time; `cluster_<method>_medoid_<k>.pdb` is that frame without its water; and `cluster_rmsd_matrix.npz` holds the matrix in nm with each row's frame and time, plotted as `cluster_rmsd_matrix.png`, time against time. Frames DBSCAN calls noise are in no cluster. Results do not change.

### Which frames a clustering read

**`cluster` and `dimred` now record how many frames they read and whether the run's equilibration is among them, and `start` can begin them later.** Both read every frame, the relaxation from the starting structure included, and said nothing about it, though a relaxation can come out as a cluster or a principal component of its own. The default is unchanged, so results already analysed stay as they were; `findings.frames` in `options.json` now gives the frames read, the first, and the equilibration Chodera's method detects in the RMSD of the selected atoms from the first frame. `start` (in ns, 0 by default) begins at the first frame at or after a time, and `start: equilibrated` after that equilibration; a later time on a trajectory with no clock is refused. The `frame` column of their data files is the frame of the trajectory analysed, so it begins where they began. Results do not change unless `start` is set.

### t-SNE on a short trajectory

**`dimred` with `methods: [tsne]` now runs on a trajectory of five frames or fewer.** The perplexity was min(perplexity, max(5, n/4)), whose floor of 5 is not below the number of frames when there are five or fewer, and t-SNE refused to run. It is now min(perplexity, max(1, (n - 1)/3)), which stays below the frame count, and the value used is recorded under `findings.tsne`. Results change: t-SNE embeddings of trajectories under 120 frames at the default perplexity of 30.

### PCA axes with MDS beside them

**The PCA figure's axes now say each component's share of the variance whichever other methods run.** MDS cleared the attribute that held PCA's shares, so with `methods: [pca, mds]` the PCA axes read "PCA 1" and "PCA 2" in place of "PC 1 (98.5%)". MDS now leaves them alone. Results do not change; the PCA figure's labels do.

### The Ward dendrogram is the Ward clustering

**With `linkage: ward`, the saved dendrogram and `hierarchical_linkage.npy` are now the hierarchy that labelled the frames.** The labels came from Ward's linkage on the frames as points (the superposed coordinates, or a classical MDS embedding of the pairwise RMSD), while the dendrogram and the linkage file were built by average linkage on the distances: cut at the number of clusters asked for, they agreed with the labels to an adjusted Rand index of 0.64 on a drifting trajectory. Now both are built with SciPy's Ward on the same points, which agree to 1.0, and which points they were is recorded under `findings.hierarchical`. Results change: the dendrogram figure and `hierarchical_linkage.npy` of Ward clusterings; the labels do not.

### The k-means seed is in the record

**`cluster` now writes `random_state` and `n_init` to its `options.json`.** Both were settable and both decide which local optimum k-means finds, and neither was recorded, so a clustering could not be repeated from its record or told apart from one run with another seed. Results do not change.

### Ligand RMSD over heavy atoms, with the ligand's symmetry

**`ligand_rmsd` is now taken over the ligand's heavy atoms, at the relabelling of a symmetric ligand that fits each frame best.** It counted every ligand atom, hydrogens included, and took the atoms as labelled, so a benzene turned by 60 degrees about its axis, lying exactly where it was, read 0.200 nm (0.139 nm over its carbons). Now hydrogens are left out by default (`include_hydrogens: true` counts them), and each frame's RMSD is the smallest over the automorphisms of the ligand's bond graph from the topology, atoms matched to atoms of the same element carrying as many hydrogens, with the same bonds and, where the topology records them, the same bond orders, with no refitting (`symmetry_corrected: false` turns this off). The same benzene reads 0.000 nm. The search stops at 10,000 automorphisms and says so; a ligand whose topology records no bonds is taken as labelled, and that is said. Where the topology records no bond orders and the ligand no hydrogens, a ring whose double bonds alone tell its atoms apart is read as more symmetric than it is. Which atoms were used, how many automorphisms, and the largest correction are recorded in the findings. Results change: every ligand RMSD with hydrogens in the ligand, and those of symmetric ligands that turned onto themselves.

### Ligand RMSF across a periodic face

**`ligand_rmsf` now follows the ligand across periodic faces before taking each atom's fluctuation, the same way `ligand_rmsd` does.** It read the fitted coordinates as stored, so an atom written on the far side of the box in some frames fluctuated by a box length: a bound ligand on a face of a 5 nm box, stored on the far side in 31 of 200 frames, read an RMSF of 1.80 nm against a true 0.035 nm. Both analyses now take the ligand from one shared function, so they read the same ligand. Results change: ligand RMSF where an atom of the ligand crossed a face of the box as stored.

### A ligand far from the first alpha carbon

**`ligand_rmsd` now follows the ligand across periodic faces from the alignment atom nearest it in the first frame.** It started from the first alignment atom, the N-terminal alpha carbon, and the first frame's minimum image is the true separation only under half the box: on an elongated receptor with that atom 4.4 nm from the ligand in a 6.8 nm box, the first frame took the wrong copy and a rigid complex tumbling in its box read a ligand RMSD of up to 13.3 nm, in a cube and in a rhombic dodecahedron alike, and also after the loader's imaging. From the nearest atom the same complex reads under 0.001 nm. Results change: ligand RMSD of complexes whose first alignment atom is more than about half a box from the ligand.

### A centre-of-mass distance in a dodecahedron

**`pair_distance` with `measure: com` now takes the shortest periodic copy in a cell of any shape.** It folded each Cartesian component by its box length, which is right only for a rectangular box: in the rhombic dodecahedron the setup builds, 28% of random pairs came out on the wrong copy, by up to 4.68 nm, and two centres 0.5 nm apart across a slanted face read 5.416 nm. Now the fractional coordinates are rounded with the cell vectors and the 26 neighbouring translations are compared, keeping the shortest, and the warning that a pair is near the limit of the convention is set at half the shortest periodic repeat rather than half the smallest box length. `measure: closest` was already right. Results change: centre-of-mass distances from triclinic boxes.

### Shape descriptors

**`moments_of_inertia` now also gives, per frame, the asphericity, acylindricity and relative shape anisotropy of the selection's gyration tensor.** The three principal moments separate a rod from a disc, but a reader comparing shapes wanted the descriptors polymer and protein papers quote. From the eigenvalues l1 <= l2 <= l3 of the mass-weighted gyration tensor, b = l3 - (l1 + l2)/2, c = l2 - l1 (nm^2) and kappa^2 = (b^2 + 3c^2/4)/(l1 + l2 + l3)^2, as Theodorou and Suter define them (Macromolecules 18, 1206, 1985), are written to `moments_of_inertia_shape.dat`, and each one's mean after equilibration is recorded in the findings under its name by the statistics every per-frame series uses. Checked against an independent computation and against shapes solvable on paper: a rod gives kappa^2 = 1, a cube 0, a spherical cloud under 0.005 and a flat square 1/4.

### B-factors matched to their own residues

**The B-factor comparison now matches each residue to its own deposited B-factor, by chain ID, residue number and insertion code.** B-factors were keyed by chain order and number alone, so trypsin's GLY 184A (B 9.49) and TYR 184 (B 20.72) were both compared with 20.72, and a run of 1HHO's chain B alone was compared with chain A's B-factors (VAL 1 against 70.91 rather than its own 25.93). `bfactors_from_pdb` now keys by (chain ID, number, insertion code); residues are matched by the insertion code where the trajectory carries it and by file order within a number where it does not; and chains are matched by ID, falling back to order only where the trajectory carries no IDs (MDTraj 1.10 drops them when it slices), with `findings["chains_matched_by_order"]` saying so. Results change: correlations on structures with insertion codes, and on runs of some of a structure's chains.

### Insertion codes from any structure file

**Insertion codes are now read from whichever file gave the topology, PDB or mmCIF.** They were read only from an external `.pdb` topology, so a PDB loaded as the trajectory itself, or a trajectory given an mmCIF topology, lost them: trypsin's GLY 184A and TYR 184 came out as two residues numbered 184 in one chain, and the per-residue tables held a duplicated row. The loader now reads the codes from the trajectory file where it carries the topology, and mmCIF files are read for `_atom_site.pdbx_PDB_ins_code`, keyed by atom id and author residue name and number as MDTraj names the atoms. Results change: per-residue tables of such loads gain their `insertion` column and lose the duplicated rows.

### Stride across several trajectory files

**Frames loaded with a stride from several files now carry the times they were written.** MDTraj strides each file on its own from its first frame, and the loader timed the frames as one stream: two files of five frames at stride 2, saved every 10 ps, are frames 0, 2, 4, 5, 7, 9 of the run, written at 10, 30, 50, 60, 80 and 100 ps, and read 10 to 110 ps. The loader now reads each file's length and builds every frame's index in the run (`loading.written_frames`), and the clock is set from those. Files whose lengths are multiples of the stride, and single files, read as before. Results change: time axes, and durations taken from them, of multi-file loads with a stride where a file's length is not a multiple of it.

### Radius of gyration weights and chains

**A radius of gyration is now weighted as `options.json` says it is, and a virtual site weighs nothing.** One atom without a mass, such as a TIP4P water's charge site, turned the whole radius unweighted while the options still read `mass_weighted: true`. A virtual site (element VS, which MDTraj also gives any atom whose element it cannot read) now has zero weight and a finding names such atoms; where no atom has a mass or one carries no element at all, every atom is weighted equally, `mass_weighted` is recorded as false and a finding says why. `by_chain` wrote bare columns numbered by position with no header, against a docstring promising a frame column; it now writes a table with `total` and one `chain <ID>` column per chain, named by chain ID as `end_to_end` does, and the legend names the chains the same way. Results change: the radius of gyration of a selection holding a virtual site, which was unweighted, is now mass-weighted.

### RMSF over the equilibrated frames

**RMSF is now computed over the frames after equilibration, found by the same detection every per-frame mean uses.** It averaged every frame, so a relaxation away from the starting structure was read as fluctuation: a loop of 3PTB relaxing 0.4 nm over the first 300 of 1000 frames read 0.0819 nm against 0.0514 after the discard and 0.052 by construction. The start is now detected on the RMSD of the fitted atoms from the reference frame (`statistics.summarise`), the fluctuations are taken over the frames after it, and the frames used are recorded as `findings["frames"]` and said on the figure. The option `start` gives the start instead, as clustering and dimred take it (a time in ns, `0` for every frame). Results change: RMSF of any run that relaxed from its starting structure is lower, and is the equilibrium fluctuation.

### Per-residue RMSF as GROMACS gives it

**A residue's RMSF is now the square root of its atoms' mass-weighted mean squared fluctuation, sqrt(sum m_i MSF_i / sum m_i), which is what `gmx rmsf -res` reports.** It was the unweighted sqrt(mean MSF) while its comment said it agreed with GROMACS, so a residue with a mobile hydrogen among rigid heavy atoms read more than 1.5 times the GROMACS value. The formula is stated in the docstring and in `options.json`; atoms with no known mass are weighted equally and a finding says so, and a virtual site has no weight. A trajectory of one frame, which returned an RMSF of zero for every residue with status ok, is refused with `analysis.sampling.too_few_frames`. Results change: per-residue RMSF over a selection with several atoms per residue; the alpha-carbon default is unchanged.

### Periodic warnings reach the mean

**When an end-to-end distance or a set of moments of inertia is marked by the periodic box, every reader of its mean is now told, and the mean has no error bar.** Both analyses kept the warning in a top-level `findings["not_a_measurement"]`, which the report, the GUI and the Agent never open: they read `findings["mean"]`, so a chain folded by the box was reported as a mean with an error bar and nothing else. The warning is now written into the mean's record, its standard error is withheld, and the figure's legend says why there is no error bar. The top-level finding stays where it was.

### Moments of inertia in the default box

**Moments of inertia now mark a molecule as broken across the periodic boundary only when it is.** The test compared the selection's extent against the smallest box vector, and in the rhombic dodecahedron setup builds by default every vector is a box length long, so whole proteins were marked: 1AKE, 8.54 nm across in a cell 10.39 nm long, was flagged though its narrowest width is 7.35 nm and no bond was broken. The test is now direct: a bond longer than half the cell's narrowest width, which the marking names with its frame. A selection without bonds is still compared by its extent, against the narrowest width.

### End-to-end distance past half the box

**A chain's end-to-end distance is now its length, however long it is against the cell.** It was taken between the two ends under the minimum-image convention, on coordinates the loader had already made whole, so a chain extended past half the box was folded back the short way round: a straight 10-residue chain 3.420 nm long in a 4.62 nm cube (the box setup's padding rule gives it) read 1.200 nm with no warning, and the warning that did exist tested the folded distance, which the folding itself keeps under the bound it tested against, so it could not fire. The distance is now the length of the sum of the minimum-image steps from one residue to the next along the chain, the same for a chain stored whole or wrapped into the cell, and the run is marked where an end comes within 1.0 nm of a periodic image of the other end, found exactly over the lattice for any cell shape. The cell's narrowest width is a new shared helper, `analysis.base.narrowest_width`. Results change: end-to-end distances of chains longer than half the box were too short, and are now their length.

### `protein` is the whole protein

**`protein` now covers every amino acid the force fields write.** MDTraj
decides a residue is protein by its name, and its list lacked AMBER's
disulfide cysteine CYX, protonated aspartate ASH, histidines HID, HIE and
HSP, the NHE and NH2 caps, and (MDTraj 1.10) CHARMM's HSD. On a system with
disulfides every bridged cysteine fell out of `protein`: trypsin's SASA
covered 211 residues of 223 (96.2 against 92.5 nm2, the holes' neighbours
exposed), its DSSP changed at 38 residues, its radius of gyration read 1.1%
large, and the protein side of each ligand analysis did not see them. The
names are added to MDTraj's own list, with their one-letter codes, the
moment MDTraj's topology loads in a process that imported this package,
whichever was imported first (`fastmdxplora/protein_names.py`), so every
analysis, the GUI, a typed selection and `backbone` and `sidechain` mean
the same protein. The finding that named HIE, HID and HSP is gone with the
hole. Results change on a topology that keeps these names (one from AMBER's
tleap or a GROMACS force field): the analyses cover the whole protein, and
equilibration's positional restraints on `protein` hold its bridged
cysteines and histidines too, which they had left free.

**The alpha-carbon default is `protein and name CA`** (RMSD, RMSF, cluster,
dimred, and the fits of the order parameters and the B-factor comparison).
`name CA` also took a calcium ion, whose residue and atom are both named CA:
on 3PTB a rigid protein beside a calcium that moved 1.5 nm read an RMSD of
0.1 nm, and RMSF gave the ion a row.

### The Sequence folds as the settings' sections do, and starts closed

### The molecule keeps its size as the Sequence or the Playback opens

**Fixed:** opening the Viewer's Sequence made the molecule narrower (about
100 pixels in a window 900 high), its lines taken from the molecule's
height, and opening the Playback did the same. The molecule is sized with both closed
and keeps that size: what either shows pushes the rest down, and the column
under the header scrolls to reach it.

### No folder named or opened where no study is open

**Fixed:** `fastmdx gui` in a folder that holds no study printed "The file
.../.fastmdxplora-no-current-run does not exist." in its terminal on a Mac:
the page took the name the GUI gives when no study is open (a folder never
made) for the study's folder, and Open the folder asked `open` for it. That
name is no longer shown as a folder or a title, the study menu offers no
folder with no study open, and nothing that is not there is opened.

### The Sequence and the Playback start closed

**The Viewer's Sequence has the same marker as the settings' sections**,
and it and the **Playback** start closed until first opened, then stay as
they were left; the settings' sections are as they were. The keys play the
frames with the Playback closed. The Sequence's marker was a character of
the text, smaller than the sections'.

### The Viewer has the window, in one shape, and each page one band

**Opening the Viewer folds the sidebar and the side panel**, and another
page brings them back as they were. Pointing at a folded column's tab shows
the column over the page for as long as the pointer stays on the tab or the
column; a click on the tab, then at the column's edge, keeps it open, on the
Viewer until it is folded there again. **The molecule is 4 wide to 3 high**,
as large as the window allows with the sequence above it and the playback
under it in view, and centred with its settings beside it, the page's
header lined up over them; it took every pixel of width it was given. **The
Sequence and the Playback fold** as the settings' sections do, and stay as
they were left. **Each page's header is one band across the centre
column**, its rule under it; it was the width of the page's text, a strip
of another colour over the column's own ground.

### The sidebar, rebuilt

**The sidebar reads top-down and fits a laptop's screen.** The product's
name alone at the top (the product's expansion is with the citation now; a
hosted service's own line still shows under its name). The study on screen as a
card: its name and one line of where it stands (Running, Completed,
Stopped, Failed) with the platform, and, when the page stops hearing from
the server, that too; pressed, it opens the workspace's newest studies to
switch to, All studies, Open another folder, and the study's folder with
Open the folder (this replaces Load available study and the Output
button). Each page has a line icon in place of the grey squares, All
studies says how many studies the workspace holds, and the Agent and the
Config builder stay under New study. Where a run stands is a card shown
only while it runs, or after it stopped or failed: its stage and how far
it is, the stages as one bar (each named when pointed at), which stage of
how many, the time left, its step, pause and refresh, and for a stopped or
failed run **What would fix it**, which opens the Overview at that card. A
finished study has no card. At 900 pixels the old sidebar ran past the
window, its foot over the stage list and its buttons out of reach. The
standalone dashboard has the same sidebar.

### Preferences and the citation are dialogs

**Preferences** and **Cite FastMDXplora**, in the settings menu, open as
dialogs over the page shown, as Agent settings does; they were pages.
Escape, Close or a click outside closes any of the three, and focus goes
back to the gear. Preferences are kept in the browser and applied as they
change, with **Restore defaults**; a reload lost every one of them. Six
that changed nothing are gone (ligand representation, depth fog, compact
mode, reduced motion, which the page takes from the system, advanced
metrics and the scientific notation threshold), as is the telemetry
polling interval: the page is told of changes as they happen, and falls
back to its own poll where a proxy holds them. The Viewer's background is
**Ground**, dark or white, as its button says; two of its three blacks were
one colour. **Rename for display** and **Ligand residue** moved to the
study card's menu, kept for each study by its folder. The citation's
reference and its BibTeX each copy in one click, in the standalone
dashboard too.

### The top bars are one height

**Each page's title bar is the side panel's tab bar's height**, its title
centred in it and its rule on the same line; it was 11 pixels taller, the
title near its foot. The sidebar's name sits on the same line, and folds
with the side panel's own button.

### Backbone angles says what is plotted

The line under the plot gives the residues, the frames and the unit, and no
longer names the program that computed them, in a study whose angles were
kept before too.

### The Agent analyses a study again, when told

**Told to add an analysis to the study open, to analyse it again or to
write its report again**, the Agent replies `DO: analyze again rmsd sasa`
or `DO: write the report again`, read from that one line by a strict
pattern. The analyses named are checked against the software's own, the
person is asked what will run and what is kept aside, and the phase
command runs with `--rerun` on a yes; a name the software does not have is said, and nothing
runs. Through an AI app, `ask_agent` says `run_phases_again` does it.

### An AI app runs a study's analysis or report again

**`run_phases_again` in `fastmdx mcp`** runs a study's analysis, its report
or both again in its folder, by the phase command with `--rerun`, once
the person agrees: the analyses named (by default those it ran last), what
is replaced kept in `previous/`, under the workspace's one-study-at-a-time
rule. A quick one says it is done; a longer one runs on after the AI app
closes. Not offered by a read-only server. An AI app could start a study
only in a folder never used.

### Analyze again and Write it again, from the GUI

**The Analysis page's Analyze again** runs the study open's analyses again
in its folder: the analyses it ran last offered ticked and every other one
this release has to add, what is written again and what is kept in
`previous/` said before anything starts, and the analyses shown as they are
written. It runs `fastmdx analyze --output <study> --rerun`, or `fastmdx
explore --include-phase analysis report --rerun` where the study has a
report, which is then written again too. A study of several runs is
analysed run by run, and its comparison built again. **Write it again** on
the Report page runs `fastmdx report --output <study> --rerun`, from the
report settings the study recorded, and writes each run's report for a
study of several. The GUI ran a study's phases only into a new, empty
folder.

### The lab's mark, and a sidebar that covers what scrolls under it

**The AAi Research Lab's logo is the tab's icon and the avatar at the foot
of the sidebar**, in the GUI on a person's own machine and in the standalone
dashboard (inlined, so the page still stands alone). A hosted GUI gives
its own with `--product-logo` (PNG, JPEG, GIF, WebP, ICO or SVG, at most
256 KB); the avatar is the person's initials wherever the proxy names
somebody. The tab had no icon, and the avatar was an empty grey circle.

**Fixed:** the sidebar's name at the top and avatar at the foot sat inside
its padding, so what scrolled under them showed through beside them and
below the foot. They reach the sidebar's edges now.

### `fastmdx config` writes the template

**`fastmdx init-config` is now `fastmdx config`**: with no file named it
writes `fastmdxplora.yml` where it is typed, and `-f FILE` (`--file`) names
another. `--minimal` and `--force-overwrite` are as before. The old name
stops with exit 2 and says where the command went.

### A phase command is explore with one phase

**`fastmdx setup`, `simulate`, `analyze` and `report` are `fastmdx explore
--include-phase` with that one phase**, through the same code: what one
does, the other does. Given an `--output` that holds a study and no system
or config, a phase command runs on that study from the settings it recorded
(`resolved_config.yml`), with the options given laid over them; a study
moved since keeps reading its own frames. An outside trajectory and
topology need no system.

**A phase whose output is already in the folder runs again only when
asked.** `--force-overwrite` removes what it wrote before; `--rerun` keeps
it in the study's `previous/<phase>`, one copy of each phase, with its
manifest record. Either way, the phases after it that read it (a report
written from the analyses before, analyses of frames a simulation run
again no longer has) are set aside the same way and named, with the
command that writes them again, and their records leave the manifest until
they do. A campaign is run again run by run and its comparison rebuilt,
as it is when one of its runs is analysed again on its own. Neither is
done while a run of the study is going. A study that stops before any
phase runs now says why.
From Python, `explore(..., keep_previous=True)`. A report bundle leaves
`previous/` out.

### Tags and a note on a study

**A study can carry tags and a note of the person's own** ("wild type",
"JCIM Fig. 4"; "Ca²⁺ missing, rerun before quoting"), kept in its folder in
`study_tags.json`, beside its records and never in them, so they go where
the study goes. All studies shows them on each card, edits them there
(offering the tags used as one is typed), narrows the cards to a tag
clicked, and searches them. Through `fastmdx mcp`, `list_studies` gives
each study's tags and note and lists those with a tag, and `tag_study`
adds tags; removing one and writing the note stay with the person, and a
read-only server writes neither.

### A study's card before it has a figure

**All studies shows two cards a row**, each figure wide enough to read (one
a row on a narrow window), and **a study that has plotted no figure yet
shows its protein's backbone**: the Cα trace (a nucleic acid's phosphorus
atoms) from the structure the Viewer renders first, seen face on, coloured
from the N terminus (purple) to the C terminus (green), the nearer part
darker, broken where a chain ends or a loop is missing. It was a grey box
with the study's name, which is still shown where there is no structure.
Read from the PDB's own lines on the server, kept in memory and never
written into the study.

### Every page's heading on one small line

**A page's heading is one line, as a chat's title is**: the page's name at
body size, what the page is beside it in smaller muted type, cut short with
an ellipsis rather than wrapped, and the page's actions at the right in
compact controls, at one height on every page (39 px under the shell's
padding; the title had been 20 px bold, and the subtitle and actions
wrapped onto a second line where space was short). On a phone the name
alone, with the actions beside it where they fit.

### A pocket's volume over the frames

**The Viewer's Pocket volume section** plots, for a study with a ligand, how
much room the protein leaves in the ligand's pocket in each frame played,
counted on a grid as POVME counts it (within 4 Å of the ligand's place in
the first frame, beyond every protein atom's van der Waals radius, inside
the hull of the pocket's residues, joined to the ligand's place), the frames
fitted on the pocket. A click on the plot shows that frame, and **Show the
pocket** renders the empty space of the frame shown as a surface
(`GET /api/pocket-volume`, `/structure/pocket.dx`). Checked against a
known answer: a shell of protein atoms closing about a ligand.

### A contact map tied to the structure

**The Viewer's Contact map** gives each pair of the protein's residues the
share of frames played they were in contact in (heavy atoms within 4.5 Å,
MDTraj's closest-heavy contact; neighbours in a chain left out). Pointing at
a cell names the pair; a click selects both residues and joins their closest
heavy atoms in the frame shown with a dashed line, as the frames play, with
how far apart they are. Two states the cluster analysis found are compared
pair by pair (**State** B **vs** A), red where a pair is in contact more often
in B and blue where more often in A, with a key under the map saying which
colour is which
(`GET /api/contact-map`, `/api/contact-pair`; `/api/states` now gives each
frame played its state).

### Backbone angles tied to the frame

**The Viewer's Backbone angles section is a Ramachandran plot of the frames
played.** Every residue's φ and ψ over every frame is plotted in grey, each
residue in the frame shown as a dot that moves as the frames play, and the
residue chosen (from a list, or selected in the structure or the sequence)
as its path over the frames with a ring at the frame shown. A click on the
path shows that frame; a click on a dot follows that residue and selects it.
A key under the plot shows each mark beside what it is, the residue chosen
named in it; the path is faint at the first frames and solid at the last.
The angles are MDTraj's, from the frames played (`GET /api/backbone-angles`).

### Movies from the command line and from an AI app

**`fastmdx movie`** makes a movie of a study's frames without opening the
GUI, and **`make_movie`** does it for an AI app through `fastmdx mcp`. The
movie is the Viewer's own: the GUI is started for the study on this
computer, a browser with no window opens its Viewer and shows a view saved
with the study (or the Viewer as it opens), changed as asked, and the
Viewer renders each frame and has ffmpeg encode it into `movies/`. It needs
Playwright's Chromium, or Chrome or Edge; a read-only `fastmdx mcp` does not
offer it.

### Smoother movies

**A movie can put frames in between the frames played.** A study saves a
frame every so often, and a movie of its frames jumped from one to the next.
The Movie section's **In between** puts 1, 3 or 7 frames between each two,
each atom moved in a straight line from its place in one frame to its place
in the next (`/structure/frames.dcd?...&span=&between=`). They are not
simulated, and the movie's record says they were interpolated; since a
straight line between two places of a molecule turning is a molecule
shrunk, frames shown as written are superposed on the backbone first.

### A colour chosen in the Viewer stays chosen

**A study's first state no longer resets the Viewer.** The page treated the
first state it was sent as a change of study and cleared what the Viewer had
already loaded for that same study: a colour chosen in the first seconds (a
result's, say) fell back to the spectrum, with its bar hidden.

**"Run" no longer takes back a colour the person chose.** In a study of
replicas the colour by run is chosen the first time the runs played together
are offered. On a slow machine they arrive after the person has chosen, and
the choice was replaced by "Run". It is now chosen only where nobody chose a
colour (in the list, by a saved view or a scene). CI's browser leg failed
on both, waiting for the mean RMSF's bar.

### The Viewer loads a structure once

**A structure asked for twice while it loads is loaded once.** As the page
opened, the structure's state could arrive twice before the first load had
finished, and each asked for the structure: it was loaded and rendered
again, the Viewer's engine empty for a moment between the two. Besides the
second render's time, anything that read the atoms then found none, which
is why the browser tests of the pocket and of the solvent-free structure
failed now and then (once in five or six openings here).

### A preparation repeats to the last velocity, and a runaway packing is caught both ways

**`state.xml` is the same file from the same seed.** The velocities setup
saves were drawn on whatever platform the machine offered, and the CPU and
GPU platforms do not draw the same velocities twice from one seed: two
preparations of a bilayer matched in every position and in no velocity (up
to 8e-8 nm/ps apart), and four of 2POR on an RTX 4090 gave four different
`state.xml` files beside one `solvated.pdb`. They are drawn on the Reference
platform, which drew the same bytes every time; for 26,000 atoms it takes
about two seconds. A study that minimises first, the default, draws its
velocities again from `simulation.random_seed` and was not affected.

**A packing that runs away is packed again however it says so.** Where the
relaxation ended on NaN positions without stopping, OpenMM met them placing
the water and Python said "cannot convert float NaN to integer", which the
retry let through: 2POR stopped on it once in four on an RTX 4090.

### The standalone dashboard is laid out as the GUI is

**`report/dashboard.html` reads like the GUI**: the same sidebar (the study,
its Progress, the settings menu with the three schemes) and the Overview,
Analysis, Report and Files pages, written in the GUI's markup and styled by
the GUI's own stylesheet, inlined, so the two cannot drift apart. Each series
is plotted from its numbers by the GUI's chart script, its figure one click
away; the report is shown as the Report page shows it, with what the report
phase could not produce; every file is listed as the Files page lists it.
The page had a layout of its own, with figure cards to resize. The Viewer,
the Agent and the Config builder need the server and stay in `fastmdx gui`.

**Fixed:** the phase in progress was always taken to be the simulation, so a
run analysing or writing its report read "Simulation: report" with the
analysis not yet done, on the GUI's Overview and on the page; and the page
read its phases without the live record, so a first run's page said every
phase was "Not run".
### A bilayer is packed from the setup seed, and packed again if it fails

**A membrane study prepared twice with one `setup.random_seed` is the same
system.** OpenMM packs a bilayer with a short simulation whose integrator it
makes itself and never seeds, so four preparations of 2POR with one seed gave
four systems, 279,726 to 279,807 atoms. The packing is now seeded from the
setup seed and the seed it used is recorded (`bilayer.packing_seed` in
`setup_parameters.json`); the methods paragraph and the report's
Reproducibility section say a bilayer prepared so repeats, and say a bilayer
prepared before does not.

**A packing that runs away to a NaN is packed again with the next seed**, up
to three times, each attempt in the log and the number of packings recorded
(`bilayer.packing_attempts`). 2POR's packing stopped the network validation
corpus on 2026-10-04 with "Particle coordinate is NaN" after 14 minutes,
having packed the night before. After the third, setup refuses with
`setup.membrane.packing_failed`, naming the lipid and the seeds tried, where
it said only OpenMM's message and that the software did not know the answer.

### Runs together while they run

**A run still running is played beside the others**, from the snapshots it
has written: each frame beside the snapshot it had written last by that
frame's time, fitted on the backbone as the finished runs are, said to be
running, and rendered again as it writes more without the frames played
being loaded again. While no run has finished, the first to have written
snapshots is played. A run still running had been left out until it
finished.

**Fixed:** frames asked for while the structure was still on its way were
replaced by it when it arrived.

### The frames arrive in pieces

**The Viewer plays the frames from the first piece while the rest arrive**,
which waited for the whole trajectory, up to 120 MB, before it showed a
frame: over a tunnel or from a hosted GUI, a large system waited for all of
it. The frames are sent as XTC, about a third of a DCD's size, each
coordinate to a hundredth of an angstrom, in pieces of up to two million
atoms times frames, and how many have arrived is said beside the transport.
The frames superposed are read as XTC too. The DCD stays for what reads the
frames on the server. `GET /api/frames-pieces`.

### Another study beside this one

**The Viewer plays another study beside this one**, under **Beside another
study**: a wild type and its mutant, or two related proteins. Their residues
are paired by sequence and the substituted ones listed; the other's frames
are fitted on the paired alpha carbons to this study's first frame and timed
by simulation time, since two studies need not save frames alike; and this
study's protein can be coloured by the difference in RMSF. `GET /api/beside`,
on loopback only.

### The states a study visited

**The Viewer lists the states the cluster analysis found**, under
**States**: each with its share of the frames and a representative, its
medoid among the frames played, shown with a click. **Compare** sets one
state's representative in grey beside another's, fitted on the alpha
carbons, and colours the protein by how far each residue moved between
them. `GET /api/states` and `/api/state-difference`.

### A study's main motion

**The Viewer shows a study's main motions** under **Main motions**: its
principal components, swung as a backbone from two standard deviations one
way to two the other, and as lines from each atom to where the motion takes
it, placed on the first frame played, with each motion's share of the
fluctuation said. `dimred` now keeps the motions themselves
(`dimred_pca_modes.npz`), where it wrote only each frame's projection; a
study analysed before has them found from its frames, and is told so.
`GET /api/motion`.

### Where the ligand and the water went

**The Viewer shows where the ligand and the water went over the frames
played**, under **Over the frames**: an occupancy map of each, as VMD's
VolMap gives one, the fraction of frames in which an atom is near each point
of a half-angstrom grid, the frames fitted on the ligand's pocket to the
first frame, rendered as a surface at the share of frames chosen (bulk water
reads about 32%), and written with the study as OpenDX. **Water sites**
places the sites the `water_sites` analysis found, as spheres coloured by
whether one molecule held each. `GET /api/occupancy`, `/structure/occupancy.dx`
and `/api/water-sites`.

### Fixed: a water site on a turning protein

**`water_sites` finds a site where it is on the protein, however the protein
turns.** It clustered water positions as the trajectory stored them, so a
water held on a protein that turned in its box traced an arc, which was
rejected as a surface or split into sites at part of their occupancy: a
water held throughout a run on a residue turned through 180 degrees was
reported as no site. Each position is now moved and turned with the fit of
the site's atoms onto the first frame's, sites are given in the first
frame's coordinates, and `fitted_on` in the findings says how. Results of
studies whose protein turned change.

### Replicas coloured by their mean

**A study of replicas is coloured by their mean** in the Viewer, which
offered no result for a study of several runs: "RMSF, mean of 3 runs" over
the runs of the run played's atoms, and the same for the other per-residue
results, each residue's standard error across the runs and each run's own
value in the Selection tab. Runs that differ by more than their seed are not
averaged: the run played's own values are offered, and said to be. A scene
written from such a study is coloured by the same mean.

### The runs of a study, played together

**A study of several runs plays its runs together in the Viewer**, which had
nothing to show for one. The first run with a trajectory is played as any
study's frames are, and every other run of the same atoms is rendered beside
it in the colour the Analysis page gives it, read at the same source frames
and fitted on the protein's backbone to the first run's first frame, so all
the runs are superposed on one shared structure. **Runs**, in the panel,
lists them, each with a box to hide it, and the runs left out (other atoms,
still running, or no trajectory yet) with why; **Coloured by** offers **Run**, and is set to
it. A run with fewer frames is not shown past its last; the other runs are
hidden while the frames played are not fitted as they are. A scene written
from such a study is of the run played alone, and says so.

### The Agent proposes a scene

**An answer about something that can be seen may end with a scene the Agent
proposes**: a frame, a colouring by one of the study's results, residues
highlighted. It is shown under the answer in words, with a name and a **Write
this scene** button; nothing is written until it is pressed, and the scene is
then kept with the study and shown in the Viewer. The Agent's tools still only
look. Its one `SHOW:` line is read by a strict pattern, and a part the pattern
does not allow drops the proposal, never the answer. `POST /api/scenes` takes
atoms to highlight, as `write_scene` in `fastmdx mcp` does.

### The report lists the scenes

**`report.md` lists the scenes written with the study under Scenes**, after
the results, each linked from the report and said in a line: its frame,
representation, colouring and superposition. A scene opens as it was shown
in any viewer built on Mol\*, dropped on molstar.org or opened in the GUI;
the report links it rather than embedding a viewer. **Fixed:** Python 3.12
warned of an invalid escape sequence in `report/document.py` each time the
package was imported (`Mol\*`, the Markdown for Mol*).

### Movies tested on every job

The encoding of a movie is tested against a stand-in ffmpeg on every job:
which encoder is chosen and why, the command ffmpeg is given, and what is
said when it fails. CI's Linux jobs install the real ffmpeg for the tests
that encode a real movie, which had been put in the corpus job's
environment, where no movie test runs, so they skipped where coverage was
measured. Every job lists the tests it skipped, with the reason.

### A folder that holds no study is not shown as one

**`fastmdx` typed alone opens the GUI with no study, as `fastmdx gui`
does.** It opened the folder it was typed in as the study, so a repository
checkout was shown with "No live record", as of a run that stopped before
its simulation, and its files were listed as the run's. A folder that holds
files and nothing FastMDXplora wrote, however it comes to be opened
(`--output` included), is now said to hold no study ("No study here"), with
All studies and a new study offered; a folder a run has begun in, or an
empty one about to be a study, is opened as before.

### A contributor agreement

**Contributors sign the FastMDXplora Contributor License Agreement once**
(`CLA.md`), with a comment on their first pull request, which a check asks
for and records in the `cla-signatures` branch. A contributor keeps the
copyright in their work and grants Adekunle Aina a licence to use it,
including under their patents, so that FastMDXplora goes on being released
under the MIT License and can be released under other terms where needed.
It covers past contributions too; a contributor under 18 signs with a parent
or guardian. `CONTRIBUTING.md` and the README say so.

### A movie of a structure without frames

**A study without frames, set up and not yet run, makes a movie of its
structure turned once** about the screen's vertical over six seconds, at the
frame rate and size chosen: the movie a supplement shows of a structure. The
Movie section says so before it is made.

### An AI app reads a study's views

**`fastmdx mcp` has a `views_of_study` tool**: the views the person saved
with a study in the GUI, each with its frame, representation, colouring and
superposition, the selections they named, and the scenes written with it. An
AI app asked to show something the person looked at starts `write_scene`
from their view by its name rather than guessing a frame and a colouring.
The Viewer's frames are fitted by the analyses' own superposition function,
which now fits to another structure as well.

### A scene shown in the Viewer again

**The eye beside the Scenes list shows the scene chosen in this Viewer
again**, from the view it keeps for FastMDXplora: its frame, camera,
representation, colouring, parts shown and superposition, so a scene an AI
app wrote to show what an answer is about can be turned and played from
there. A scene written without a camera, from the command line or by an AI
app, keeps the camera shown.

### Frames smoothed for watching

**Smoothed, beside Superposed under the transport, averages each atom's
fitted position over 3, 5, 9 or 15 frames centred on the one shown**, over
fewer at the ends: thermal jitter hides a slow motion, a hinge closing or a
loop folding over, and the average shows it. The frames are fitted first,
on the backbone where they were shown as written, since an average of a
molecule turning is a molecule shrunk; a centred average moves no feature in
time. An average shortens bonds a little, which the Viewer says, so
measurements are for frames as written. Movies, saved views, scenes and
`write_scene` (`smoothed_over`) carry it.

### What holds the chains together

**The Viewer shows the hydrogen bonds and salt bridges between a protein's
chains**, in a Between chains section of its panel: a dimer's interface, an
antibody and its antigen, the strands of a fibril. They are found in the
frames played by the criteria the interactions analysis applies to a ligand,
so a contact is the same contact whichever partner it holds: donor and
acceptor in different chains within 3.5 Å, the angle at the hydrogen above
120°; the centres of charged groups (Arg, Lys, a histidine setup protonated
twice; Asp, Glu) within 4.5 Å. Each is listed with the share of frames it was
present in, those of the frame shown marked, and shown in the structure as
dashed lines, blue for a hydrogen bond and orange for a salt bridge, kept
apart from the ligand's. Frames without hydrogens are said to have no
hydrogen bonds found, rather than none present (`/api/chain-contacts`).

### Frames fitted to the starting or the deposited structure

**Superposed frames are fitted to the first frame, to the structure the run
started from, or to the deposited structure the study was given**, chosen
beside Superposed in the Viewer. Fitted to the first frame, a trajectory
shows how each frame differs from where production began; fitted to the
deposited structure (`setup/input.pdb`), how it differs from the crystal,
in the crystal's frame of reference. Its backbone atoms are matched to the
frames' by chain, residue number and name, the first of alternate
locations and the first model, and residues it lacks are left out of the
fit, which says how many atoms matched. Saved views, scenes and an AI app's
`write_scene` (`superposed_to`) carry the choice. Where the frames are
fitted to another structure the first frame's water and ions are not shown,
since they no longer sit where it does.

### A picture as wide as chosen, and on no ground

**The camera button saves a picture as wide as the new Picture list says**:
2,400 pixels across as before (two columns of a page at 300 dpi), or 1,200
(one column), 3,600 or 4,800, in the view's own shape, rather than at least
2,400 and wider on a wide screen. **Transparent** saves the molecule with no
ground behind it, for a figure laid on another background.

### Movies of the frames

**The Viewer makes a movie of a study's frames as they are shown**, from its
new Movie section: from one frame to another, every so many, at 10 to 60
frames a second, as wide as the view is shown (1920 pixels across) or at
720p, 1080p or 4K, with the time of each frame in the corner, the colour bar
of a result, and one turn about the screen's vertical where asked. Each frame
is rendered as a picture, as the camera button renders one, and sent to the
GUI's server, where **ffmpeg on the same computer** encodes them as they
arrive: H.264 in an MP4 (libx264, then VideoToolbox or OpenH264), or VP9 or
VP8 in a WebM where that ffmpeg has no H.264 encoder, each encoder tried on a
test movie before it is chosen. The pictures' RGB is encoded as BT.709 and
the movie is tagged so, so a result's colours come back as they went in. The
movie is kept with the study (`movies/<name>.mp4`, its comment saying the
frames and the version that made it) and downloaded, and the frame and the
camera shown before are put back. ffmpeg is not a dependency: `fastmdx info`
says where it is found, or how to install it. The tests check each frame of
a movie is the frame it says it is.

### Scenes opened, and written by an AI app

**The scenes written with a study are listed beside its saved views, and
one opens on a page of its own** (`/scenes/<name>/view`), where the Viewer's
engine is given the scene and nothing else, so what is shown is what any
viewer built on Mol\* shows of it, with the scene's notes and its file to
download. **An AI app writes one through `fastmdx mcp`** (`write_scene`) to
show the person what an answer is about: a frame, a representation, a
colouring such as `result:rmsf`, the selections they named and atoms
highlighted in orange, with their residues labelled where asked; it starts
from a view the person saved where it names one. The tools' arguments are
held to their types and their lists of values.

### Scenes: a view as a MolViewSpec file

**A view of a study is written as a scene file in MolViewSpec, the Mol\*
team's format for what a molecular viewer shows, and opens as it was shown in
any viewer built on Mol\* (molstar.org among them).** A view lived in the
Viewer and in `viewer_views.json`, which nothing else reads. A scene is an
`.mvsx` archive written with the study (`scenes/<name>.mvsx`): the atoms
shown at the frame shown, superposed where the view is; the study's DSSP of
that frame as HELIX and SHEET records, so the cartoon is the study's and not
Mol\*'s own; the representation and colouring as the Viewer's engine makes
them (Mol\*'s themes by name, a result such as RMSF residue by residue on the
Viewer's scale); the ligand, its pocket, ions and water; the selections named,
with their colours, representations and labels, hidden ones left out; the
camera, in MolViewSpec's normalised form; the ground and the publication
look. Atoms are named by their place in the file the scene holds, which is the
Viewer's numbering. What a scene cannot hold (water at a frame, the periodic
box, a residue hidden in part) is said. The box icon beside the saved views
writes one and downloads it; `fastmdx scene STUDY --view NAME` or `--frame N`
writes one from the command line. Each is checked against MolViewSpec's own
schema in the tests, and by Mol\* loading it: the same atoms, camera, colour
theme and secondary structure as the Viewer showed.

### Spheres, and a result's colouring kept in a view

**The Viewer's representations include Spheres** (Mol\*'s spacefill, without
hydrogens unless they are shown), which the engine had and the list did not.
**A view saved while the molecule is coloured by one of the study's results
keeps that colouring**: its name, `result:rmsf` and the like, was not a word
the views accepted, so the view was saved without it.

### The lab's name and copyright

The README, the documentation and the GUI's Cite page give the copyright as
the licence does: **© Copyright 2026, Adekunle Aina, Derrick Kwan, and
FastMDXplora contributors**. The lab is named without its university, in the
README and the citation file. The README says FastMDXplora is released under
the MIT License and names Mol\* among the software it is built on.

### Play plays from the first frame

**The first Play of a finished study plays from the first frame.** The
box that follows a running study's newest frame is hidden once the study
has finished, and was still ticked, so the first Play loaded the frames at
the last one and, with nothing after it, stopped. It now follows only while
the run writes frames, and Play at the last frame starts again from the
first, as a player does (from the last, played backwards).

### The package says what it ships

**The package's metadata declares the licences of everything it ships:
`MIT AND Apache-2.0 AND ISC AND 0BSD`, with the three licence files.** It
said `MIT`, while the wheel carries the viewer build of Mol\* (MIT), which
bundles React, rxjs and others under Apache-2.0, ISC and 0BSD; the conda
recipe already said so. FastMDXplora's own code is MIT, as before. Building
the package now needs setuptools 77 or later, the first to read a licence
expression; pip fetches it for the build by itself.

### Selections, named and shown

**The Viewer selects, names, colours, hides, represents and labels atoms,
as PyMOL does, and keeps the selections with the study.** A selection typed
in MDTraj's language, the one a Config writes, is read by MDTraj in the
very structure the Viewer renders, so its atoms are those shown, by their
place in that file. What is selected, typed or in the sequence or clicked in
the structure (a ligand too), is named and listed in the panel: each with
its colour, painted over every representation of its atoms, an eye that
hides them wherever they are rendered, a representation of its own (sticks,
spheres, lines, a surface or a cartoon), labels for its residues, and
buttons to select it again, centre on it and forget it. The selections are
kept in the study (`viewer_selections.json`) and found again in whatever the
Viewer renders, the structure with its solvent or without, or the frames:
residues by their chains, numbers and names, and a typed selection by MDTraj
reading it again.

### The sequence above the molecule

**The Viewer shows the sequence of each chain above the molecule, numbered
by the structure's own residue numbers, and selects in it.** Each chain is a
line of one-letter codes with its number written over every fifth residue
(5, 10, 15 ...), a gap where numbers are missing, as in a chain numbered
like chymotrypsin, and a bar under each residue in a helix or a strand in
the frame shown, which changes as the frames play. A click selects a
residue, a drag a run of them, Shift extends and Ctrl or Cmd adds or
removes one; the structure renders the selection as green sticks, and one
residue selected is named with its selection as the analyses read it. An
atom clicked in the structure selects its residue in the sequence, a double
click centres on the selection, and the keyboard does what the mouse does.
The frame and live-status label moved onto the canvas, where the sequence
cannot be covered by it.

### One periodic box, where the water is

**The Viewer's periodic box is one box, the box of the frame shown, and the
water fills it.** Mol\*'s unit cell was made for every model the Viewer
held, and played frames are two (their topology and the trajectory built on
it): two boxes, apart once an NPT run changed the box. Each was the
parallelepiped of the box vectors from the origin, while setup (OpenMM's
Modeller) puts each water and ion in the brick of the vectors' own
components, a by b by c along x, y and z, so a rhombic dodecahedron's water
filled only part of it and spilled out of the rest. The box is now that
brick, the same volume and the same periodic images as the dodecahedron or
octahedron, placed about the water shown, or about the protein where the
frames were centred; it follows each frame's box as the frames play, is not
shown for frames turned to fit the first, and a click on it names no atom.

### The molecule stays in view

**The Viewer's settings are in a panel beside the molecule, scrolled on
their own, and the molecule and what plays it fill the height of the
window.** Representation, colouring, the parts shown, the ligand's tools,
the views saved and what is known of the structure were rows under the
canvas and a short panel beside it, so changing one scrolled the molecule
off the screen. They are now sections of the panel on the right (View,
Display, Ligand, Saved views, Information), each opened and closed on its
own; under the molecule are only the transport, the series and what holds
the ligand. On a page too narrow for two columns the panel goes under the
molecule, as before.

### The zoom zooms, and the header stays

**The Viewer's zoom buttons move the camera nearer or further.** They
changed the depth Mol\* fogs and clips at, so the molecule faded and came
back. A distance, angle or dihedral is labelled beside its line, about an
angstrom high in a light box, where it was two angstroms high on the atoms
it measured. **The ground** (the half-filled circle) shows the molecule on
white, or on dark again, and a saved view keeps it. **A page's header stays
where it is as the page scrolls**: it was placed under the page's top
padding and scrolled up by that much before it stopped, on every page.

### Views saved with the study, and a publication look

**A view of the Viewer is saved with the study under a name, and shown again
as it was.** A figure of a trajectory is a camera, a frame and choices of
how the molecule is shown, made by turning and clicking and lost with the
page: a second picture of the same view for a revised figure meant making
it again by eye. **Views**, beside the Viewer's tools, saves the camera, the
frame, the representation and colouring, the parts shown, the
superposition, the pocket cutoff and the look in the study
(`viewer_views.json`, each value checked), and choosing the view sets each
of them and the camera again. Saving is on loopback only. **The publication
look** (the page icon) gives a white ground and the outlines and shading of
the highest quality, wherever the page is rendered, for a figure saved with
the camera button. A camera set while Mol\* still had a reset of its own to
carry out (a frame can take a second to render in software) was moved from
by it; the reset is now given the camera set.

### What holds the ligand, frame by frame

**The contacts that hold the ligand are shown under the frames played and in
the structure, frame by frame.** The interactions analysis (`pl_interactions`)
said which contacts hold the ligand and how often each is present, in a table
on the Analysis page apart from the structure. It now also writes the frames
each contact was present in, as runs (`pl_interactions_frames.json`). Under
the Viewer's transport, **What holds the ligand** gives each contact, the
twelve most often present, as a row marked where it was present, with its
share of the frames; the frame shown is marked across them, and a click or a
drag shows another. The contacts present in the frame shown are rendered as
dashed lines between their atoms in the structure, coloured by kind, as the
frames play; they are the analysis's own, by its published criteria, and are
kept apart from the ruler's measurements. A study analysed before this is
told to run the analysis again to see them.

### The frames superposed

**The frames played can be fitted to the first, on the protein's backbone
or on the ligand's pocket.** They were played as written, made whole and
centred, so a protein that tumbled tumbled on the screen, and how a ligand
sat in its pocket had to be judged through the turning of both.
**Superposed**, beside the transport, fits each frame by MDTraj's least
squares on the protein's backbone, or on the backbone of the residues within
the pocket cutoff of the ligand in the first frame, and the Viewer reads
the frames so in place of those shown: at the same frame, the
measurements kept. The fitted frames are written once beside the frames
(`GET /api/frames-superposed`), and again when the frames are.

### A series under the frames played

**One of the study's series over time is plotted under the Viewer's
transport, and follows the frame.** The slider gave a frame number and a
time, and where the RMSD rose had to be found on the Analysis page and
carried back by hand. Now the RMSD, the radius of gyration or any other
series the study wrote over its frames (chosen from a list, the choice
kept) is plotted under the frames, with the frames its analysis left out as
equilibration and the mean of the rest. A line marks the frame shown and
moves as the frames play, its value is given beside it (or that the
analysis did not read that frame), and a click or a drag along the series
shows that frame. Only the trajectory's own frames are followed: a series
computed from another trajectory says so. `GET /api/series` with no
analysis named lists the study's series over time.

### The camera stays where a structure is fitted

**A structure loaded into the Viewer is fitted once, not fitted and then
moved again a moment later.** The engine sets the camera on the structure at
once, and Mol\*'s own reset, asked for when the structure was added, was
carried out at its next frame and moved the camera to a slightly different
fit of its own: on a busy machine, after the person had started to look.
That reset is now given the engine's view, so it moves nothing.

### A clicked atom of the frames is named exactly

**An atom clicked in the frames being played is sent to the server by its
index among them, and its selection is that atom's.** It went by its chain's
letter and its residue's number: where two chains share a letter the server
could not say which and gave no selection, and where two residues of one
chain share a number (184 and 184A) it gave a selection of both. The frames
are the atoms of the topology the analyses read, in its order, and record
which (`source_topology`, `shown` in `frames_index.json`), so the chain is
named by its index and the residue, where its number and name would select
another as well, by `resid`. An index that is not the atom named, or frames
of another topology, are not used, and the residue is found as before.

### A live frame moves the atoms shown

**While a study runs, each new frame moves the atoms the Viewer and the
Overview's preview already show, rather than being loaded as a new
structure.** A frame was fetched as its whole PDB, about 81 bytes an atom,
and loaded afresh: every representation built again, and the atoms being
measured or picked dropped and picked again. Its coordinates now come alone
as a one-frame DCD, 12 bytes an atom (`/structure/live-frame.dcd`), and move
the atoms as a frame played does, in about 50 ms for 2,192 atoms: the
measurement stays and its numbers follow, and the cartoon is the new frame's
DSSP. A frame of other atoms is loaded whole, as before.

### Molecules are made whole in seconds

**Making a trajectory's molecules whole across the periodic boundary, which
every analysis and the Viewer's frames do first, is now 8 to 40 times
faster, and gives the same coordinates to the bit.** MDTraj placed a second
chain by comparing every atom of it with every atom of the first, frame by
frame: 200 frames of 1AKE solvated (116,601 atoms, two chains of 3,341) took
53 s, and the 6,690 atoms the Viewer shows took 51 s. The same imaging is now
done for all frames together, the bonds walked a level at a time and the
closest contact between chains found with a k-d tree: 6.7 s and 1.3 s. The
coordinates are MDTraj's bit for bit in a cube, a rhombic dodecahedron and a
truncated octahedron, for one to eight chains with a ligand, ions and water,
each atom first thrown into a random periodic copy
(`fastmdxplora.analysis.imaging`), wherever MDTraj's compiled code rounds
each operation, as on x86-64. On arm64 (Apple silicon) MDTraj's compiler
fuses a multiplication and an addition into one rounding, so in a rhombic
dodecahedron or an octahedron the two agree within 1e-5 nm rather than to
the bit. More than 32 anchored molecules are still
placed by MDTraj, and a topology without bonds is still left as stored.

### The PDB playback is gone

**`/api/playback-info`, `/structure/playback.pdb` and the multi-model PDB they
sent are removed: the Viewer plays the trajectory's binary frames.** Nothing
has read the playback since the Viewer moved to Mol\*.
`--dashboard-max-playback-frames`, and the `dashboard_max_playback_frames`
setting, now cap the frames: 2,000 by default, fewer where they would pass
ten million atoms times frames. A trajectory that cannot be read while it is
written is played from the snapshots the run wrote, as before, and DSSP of
the frames is `/api/secondary-structure?of=frames`. Each file of the frames
is written under a name of its own and renamed into place, so two requests
writing them at once both finish and neither can be read half written.

### The Viewer renders with Mol\*

**The Viewer, the Overview's preview and the run builder's picture of the
system now render with Mol\*, through the viewer's engine, and 3Dmol is
gone.** The trajectory is played from the binary frames: a solvated
116,601-atom system, its 6,690 atoms of protein and ions shown, is sent all
200 of its frames as 16 MB, where the playback sent 149 as about 80 MB of
text. Once written, which for this system takes a few seconds of making 200
frames whole, once for the trajectory, they are loaded and shown in under
three seconds, and each frame costs Mol\* 15 to 20 ms before it is rendered.
Every control is kept: the representations, colourings and the study's
per-residue results, the ligand tools, water and ions beside the frames, the
periodic box, measuring, a clicked atom's selection and its protonation
states, the keyboard, and pictures 2,400 pixels across.

**The cartoon is the study's DSSP in every frame, and a strand paired with
one in another chain is rendered as a strand.** Mol\*'s own assignment, used
where the study's cannot be had, is computed chain by chain and pairs no
strand between chains; the Structure tab says which the cartoon is.

**The binding pocket is the residues with a heavy atom within the cutoff of
one of the ligand's, centre to centre, as MDTraj finds them, in the frame
shown.** Mol\*'s "within" took in atoms a whole angstrom past the cutoff, so
the pocket is worked out by the viewer and follows the frames; the closest
contacts are counted by heavy atoms too. **Show atom labels** labels the
ligand's atoms, as it says; it labelled the residue.

**A terminal cap is rendered with its chain.** ACE and NME, which Mol\*
counts as no part of the chain, are rendered bonded to the residues they
cap, so a capped peptide such as alanine dipeptide is whole. The atoms
picked to measure are shown, the distance, angle or dihedral is rendered by
Mol\* and follows the frames, and its label is in front of the structure.
Colouring by element colours carbon grey, as it says; Mol\* colours carbon
by chain. Spinning is a turn every ten seconds. A click names the atom and
leaves the camera where it is: Mol\*'s own click flies the camera to the
residue, which at every atom picked to measure would lose the view. What
changes the scene is done one change at a time, so a live frame arriving
while the frames load cannot leave half of each. Mol\* is sent compressed,
1.5 MB of its 5.2, and the browser keeps it until its version changes.

### Mol\* is vendored, behind the viewer's own engine

**The GUI ships Mol\* 5.12.0's viewer build and `static/viewer-engine.js`,
the one place the page is to meet it.** The engine renders the trajectory from
the binary frames as a bare canvas with no Mol\* panels, changes frames,
representations and colours, colours the protein by a study's per-residue
result, names atoms by the index MDTraj gives them in the same topology (VMD's
`resid`, in Mol\*'s VMD syntax an author number, selects other atoms than
MDTraj's `resid`, an index, so selections are to be evaluated by MDTraj and
handed over as indices), and saves a picture of the size asked for. Its
cartoon is the study's DSSP in every frame: Mol\*'s own DSSP is computed chain
by chain and pairs no strands between chains, so 1STP with each strand its
own chain, as in a fibril, was rendered with no strand at all where MDTraj finds
53. It renders on software WebGL, which Mol\* otherwise refuses. Nothing is
fetched from outside the GUI. The licences of Mol\* and of what its build
bundles ship beside it, and the conda recipe names them.

### The trajectory can be sent to the browser as binary frames

**`GET /api/frames-info`, `/structure/frames-topology.pdb` and
`/structure/frames.dcd` give the trajectory as a topology and binary frames.**
The playback is a multi-model PDB, about 81 bytes an atom a frame, capped at a
million atoms times frames, so a 116,000-atom system was sent eight frames. As
binary, 12 bytes an atom, under ten million atoms times frames, it is sent 85
and a 5,000-atom protein 2,000. The frames are the playback's, chosen and made
whole the same way, and the topology is the source's own lines for the atoms
shown, so insertion codes and a ligand's bonds are kept. Their DSSP is
`/api/secondary-structure?of=frames`. The Viewer is rendered from them.

### The trajectory is played with its molecules whole

**The Viewer's playback is now made whole as the analyses read the
trajectory.** It was the trajectory as the engine wrote it, solvent stripped
and nothing else: a chain split across a face of the box was rendered in two
pieces, and a ligand stored in a periodic copy was rendered a box length from its
protein and jumped back between frames. The analyses make molecules whole and
put each beside the protein before they measure anything; the playback, and
the DSSP the cartoon is rendered from, now do the same, so the Viewer shows what
was measured. A trajectory without a box is played as before.

### The Viewer colours the protein by the study's results, and its cartoon is DSSP

**Coloured by now offers each per-residue result the study's analyses wrote.**
RMSF, mean SASA, contact with the ligand, the N-H order parameter S², and the
RMSF the deposited B-factors imply were plots against residue number; they are
now colourings of the protein, read from the analyses' own files so the
colours say what the report says. Blue is the low end of a result's range and
red the high end (for S², the mobile end), RMSF and the RMSF from B-factors
share one scale from zero, a bar over the canvas gives the range and the saved
picture carries it, and the Selection tab gives a residue's value in each.
A residue with no value is grey, and so is one the structure shown cannot tell
from another: in a file written without insertion codes, as MDTraj writes
one, 184 and 184A of trypsin would otherwise both be given one residue's
value.

**The cartoon is DSSP, for the structure, the live frame and every frame
played.** No file the viewer is sent has HELIX or SHEET records, so 3Dmol
shaped the cartoon from its own estimate (an N-O distance under 3.2 Å), which
is not DSSP and could disagree with the study's secondary structure plot about
the same frame. DSSP is now computed as the `ss` analysis computes it, for the
playback from the trajectory's own coordinates, and on a two-chain test system
it matches the analysis for every residue of every frame. The Structure tab
says which the cartoon is; where DSSP cannot be had, or was computed from a
newer file than the one rendered, the viewer's estimate stays and the tab says
why.

### A per-residue SASA averages each chain apart

**Run per residue, SASA's average beside the per-frame table is now taken
residue by residue of each chain.** It was grouped by residue number alone, so
on a structure of several chains the copies of each residue were averaged
together and the table had one row where there were several residues; 184 and
184A of one chain were averaged together too. The per-frame table was right
and is unchanged.

### A failure is headed briefly, and a finished study is worded as one

**The Overview's health card no longer sets a failure's message as its
headline.** A message can run to a paragraph with a path in it, and "Simulation
cannot start because setup outputs are missing in /Users/.../setup. Run the
setup phase first, or choose an analysis-only workflow." was set in the card's
largest type. A failure is now headed "Stopped with an error", with its message
beneath at the size of prose; the study's standalone dashboard says the
message too. That dashboard's note on a run with no live record said telemetry
was off by default and named a flag that does not exist; it now says what the
live page says, that it is on by default and `live_telemetry: false` turns it
off. The Overview's subtitle and its charts' title said a finished study was
running: they now read "What the run did, and how it went." and "Charts".

### A test of the Viewer waits for what decides it

**The test that a finished study has no live controls waits for the study's
status, not for its frame.** It waited for the overlay's tag to change, and
on a loaded machine the frame took longer than its minute (a full suite here
on two cores); the controls follow the status, which arrives first.

### A cited figure is not scrolled away by the conversation

**A figure opened from an answer stays in view.** The Agent's page scrolls
its conversation to the end once after the next frame and twice more, at 120
and 400 ms, once the replies have laid out. A cited figure clicked before
those passes ran was opened on the Analysis page, and the passes then took
that page to its foot, the figure above the view (CI, ubuntu-latest 3.11, on
`b2ebd2b`). The passes now act only while the conversation is the page shown.
A test holds the browser's clock so the click lands before them every time.

### The Agent answers its questions about a study from the records

**With no AI model set, the start page's questions about the study open are
answered from what the study recorded.** "Summarise what this study found",
"Is this run long enough?" and "What would strengthen it most?" were each
refused, though every part of each answer is recorded. They are now said from
the records, and the answer says so: the report's line on what the run
supports, each mean with its standard error or the reason it gave none, the
checks the run was held to, how much more production the withheld means need,
what that takes at the run's own speed and the command that extends the study
in place, and that a single run's error cannot show a state the run never
left, which replicas started independently can. A study of several runs is
pointed to its runs and its comparison, and an umbrella study says first what
its windows gave: the binding free energy with its error and warnings, the
profile alone, or why there is none. Nothing is said that the records do
not hold; a question typed rather than asked from the start page still needs
an AI model, and with one set the three go to it as before
(`gui/records_answer.py`). The page's subtitle now reads "Describe a study,
or ask about the one open".

### The Overview gives the checkpoint and the last update briefly

**The health card's checkpoint and last update read whole.** The checkpoint
was given by its absolute path and the last update as a full date and time,
and both were cut off in their cells. The checkpoint is now given from the
study (`simulation/checkpoint.chk`), found by the study's folder name too
where the run wrote it through another name for the same folder, as /var
and /private/var on a Mac; the last update reads as the time today, the day
and time this year, or the date, and with the log's times now follows the
Time setting, which only the sidebar's refresh time did. Each is in full in
its cell's title.

### The Viewer reads a finished study as finished

**A finished study's frame is its last, and the controls for a run that is
writing are not offered.** Its overlay read "LATEST" with the run's age in
minutes ("age 5311m" for one three days old), and Follow, "Now" and "Pause
Updates" stood beside it, doing nothing. It now reads "LAST FRAME" with no
age; Follow and the live controls show while a run writes and while paused,
so there is a way to resume; and an age reads in seconds, minutes, hours or
days. Centring on the ligand or its pocket, and showing either, did nothing
on a structure with no ligand and said nothing: they are disabled there,
with the reason as their title.

### A report written by 2.5.8 shows its figures

**The Report page loads the figures of a study made with 2.5.8.** The report
sits in report/ and, until 1085, linked each figure from the study's root,
`analysis/rmsd/rmsd.png`. 1085 corrected reports written since, but every
study made with 2.5.8, the release on PyPI, holds the old link, and on the
Report page each of its figures failed to load (eleven of eleven on one
study). A link that names nothing from report/ but a file from the study's
root is now read as the second. The report's file is left as it was
written.

### A comparison's figures say what they were plotted from

**The overlays and trends of a study of several runs carry a chip.** An
analysis's figure has had one since 1135: the release, the frames and
options, and the command that plots it again. A comparison's figures rest
on more, one curve or point per run, each analysed by whatever release
analysed it, and said none of it. The comparison now records, as it plots
them, each figure's runs, where each is, the release that analysed each and,
for a trend, the mean and error plotted (`comparison/figures.json`), and the
Report page puts a chip under each figure that opens them. Runs analysed by
more than one release are said to be, since a difference between them may
be a difference between releases. A comparison plotted before this has no
record and no chip. The GUI guide no longer says there is no comparison
view.

### The Overview says why a study has no live record

**A finished study of several runs no longer waits for its simulation.**
Its folder keeps no live record, since each run keeps its own, and the
Overview said "Waiting for the simulation" and "Setup is under way" for it,
as for any study open without one. Now a study of several runs says how many
it has, how many completed, and that each is viewed from Runs in the
sidebar; a study being run from the GUI waits for its simulation as before;
and any other study says it kept no live record, because it stopped before
its simulation began or ran with `simulation.live_telemetry` off.

### A repair that builds missing residues is seeded

**`setup.random_seed` now seeds PDBFixer as well.** Where an atom it builds
is left within 0.13 nm of another, PDBFixer separates them with short
dynamics from an integrator it seeds only when asked, and setup never asked:
a structure with a gap could be prepared two ways from one seed (a loop
built beside a ligand ended 0.7 to 2.7 Angstrom from it over six repairs).
The same seed now gives the same structure there too.

### A structure is repaired once, with its ligands in place

**A titratable ligand's structure is no longer repaired twice.** Its pKa was
computed in a repair of the deposition with every heterogen kept, and
`prepared.pdb` came from a second repair with the ligands stripped. Building
missing residues is most of a repair's time: 5WYZ, a dimer with 79 residues
missing in five gaps, took 992 s a repair on the one CPU thread setup runs
on, and the validation corpus stopped it at 1800 s. The structure is now
repaired once, as it will be simulated: the ligands stay in it while what is
missing is built, so the residues built are kept from the ligand's atoms as
they are from the protein's, the pKa is computed in that repair, and
`prepared.pdb` is the same repair with the ligands taken out. A ligand that
cannot be given charges is refused before the repair rather than after it.

### An extended study keeps its own config, at its whole length

**The join's analysis no longer writes the last piece's config over the
study's**: after an extension, `resolved_config.yml` named the last piece's
checkpoint, its own length and no equilibration, so `fastmdx diff`, the All
studies comparison and a study run again from the file read the last
extension as the study. The study's config is now put back with `duration_ns`
the production of every piece, and analysing the study again in place reads
its joined trajectory from its own folder. A study carried on in pieces
after it was stopped is read as finished from its joined trajectory, since
the run that began its production never wrote its record.

### An analysis is named once in what the Agent and an AI app read

**A finding keyed by its analysis's own name is no longer named twice**:
`read_study` and the Agent read "order_parameters: order_parameters mean
0.8565", since the name was dropped only for a finding keyed `mean`.

### A misspelled key's fix renames it

**The fix for an unknown key now says "Rename `simulation.temprature_K` to
`temperature_K`"**, or, with no near spelling, lists the keys that block takes.
It said "Set `simulation.temprature_K` to one of: agent, barostat_frequency,
...", asking for the misspelled key's value to be a key name, in the console,
to the Agent, to an AI app and in `fastmdx resume --json`.

### A study's resolved config keeps each system's id

**`resolved_config.yml` now carries the `id` the study gave each system.** A
study that said `id: trpcage` was planned as "System: trpcage" and recorded as
`id: s1` in the config `read_study` shows as the one the run used, and each run
of a study of several systems was recorded the same way: the batch layer knew
the id and built each run without it.

### The config-language guide says how to name a structure

**`systems` and `sweep` are described in the guide** an AI app reads
(`fastmdxplora://guide/config-language`) and in the Agent's instructions, from
one text beside their declaration (`config.schema.BATCH_KEY_HELP`). The guide
listed every field and said "a key not listed here is refused", but these two
have a shape of their own and were not listed: an AI app writing from the guide
wrote `system:`, which is refused, and could not write a study that runs.
`execution` stays out, since it is how this machine schedules a campaign.

### A hosted GUI shows its service's name and the person signed in

**`fastmdx gui --hosted --product-name NAME --product-tagline TEXT`** shows the
service's name and line at the top of the sidebar, on the loading screen and in
the window's title, in place of FastMDXplora's; the citation and the links to
this software stay. The person is named at the foot of the sidebar with their
initials, from `X-FastMDX-Account-Name`, which the proxy adds to each request,
so a name changed at the service shows on the next page load. `--account-url`
is now the first item of the menu that opens there, not a link of its own.

### "AI model" wherever the Agent's model is meant

The Agent's own words say **AI model** where they mean the model that writes:
`fastmdx agent model` (which prints "AI model:" and "No AI model chosen yet."),
the `fastmdx agent` help, the GUI's Agent settings ("AI model", "AI model
name"), the messages that say none is chosen, the Agent's instructions, the
schema's help for `agent` and `agent_model`, and the docs. A water model, a
model of an NMR ensemble and the cost model keep their names.

### A mean reads the same on every page

**The report, the slides, the campaign's comparison and the stopping rule's
table now give a mean to the place its error allows**, as the GUI and the Agent
already did: the error to two figures and the mean to the same decimal place.
The report gave `0.112 ± 0.00201` beside the GUI's `0.1120 ± 0.0020` for one
record, and an energy of -123,456.7 ± 12 kJ/mol as `-1.235e+05 ± 12`, coarser
than its own error. The report's line now carries the mean's unit, and the
campaign's trend sentence gives the change with its error. One function,
`fastmdxplora.statistics.with_its_error`, says them all, including the
figure's legend and the GUI's table of a study's runs.

**A reweighted mean's spread is said as a standard deviation**, `0.2813 (s.d.
0.042)`, not `0.2813 ± 0.042`: it is the width of the reweighted distribution,
not the mean's error, and a `±` after a mean is read as its error.

### An extended study is said at the length it ran

**The methods, the list of settings, the GUI's summary, the dashboard and a
study's card now give an extended study's production across all its pieces.**
An extension writes its own `segment-NNN` folder inside the study and leaves
the study's own simulation record as the first piece wrote it, so a study run
until it knew, extended from 10 ns to 40 ns, said "Production dynamics were
run for 10 ns" beside analyses that averaged all 40, and its card (which an
AI app's `list_studies` reads) gave the last piece's length. The methods
now say "run for 40 ns in the NPT ensemble, in 4 pieces, each continuing from
the checkpoint of the one before", and the list of settings says it is the
first piece's. `fastmdxplora.simulation.resume.extended_production` gives the
total and the count.

### The methods say how each mean was determined

**The report's methods paragraph gains an Analysis part**, written from what
each analysis recorded: which quantities were averaged, that averaging began
after an equilibration period detected automatically (the latest start keeping
90% of the most independent samples, after Chodera 2016), how the correlation
between frames enters each error (the statistical inefficiency, summed over
Geyer's initial positive sequence and corrected for the sample mean), the
whole-run rule after a discard, the thresholds below which no error is given,
how many frames were discarded, a start shared with replicas, and which means
carry no error. The thresholds are read from the module that applies them, and
records written by an earlier estimator are said as such rather than described
as this one's. The methods said how the system was prepared and simulated and
nothing about the analysis behind every number.

**A study run until it knew says its rule there too**: what had to be
determined and how well, the ceiling, the replicas and how they were judged
(Student's t at each error's own degrees of freedom; Cochran's Q for their
agreement; 50 independent samples for a run judged alone), and how it ended.
One of a campaign's runs reads the campaign's record where it is named in it.

### The methods disclose an AI model's part

**A study an AI model drafted says so in its methods**, as journals ask:
whether its configuration was drafted with an AI model and approved before it
ran (`agent: assisted`), or run without being shown to anybody (`autonomous`);
any phase written outside the schema, which the validator did not check; the AI
model recorded (`agent_model`), or that none was; and that the Agent's conversations
about the study are kept with it, in `agent/conversations` (counted only where
they say anything). The manifest recorded all of this and the report said none
of it. A study a person wrote says nothing here, and an AI model named without
a mode is said as exactly that.

### The methods are on the Overview, to copy

**The study's methods paragraphs are now a card on the Overview**, as the
report gives them and written from the records as they stand, so they are
there before the report is made and follow an extension or a new analysis.
**Copy** takes them as plain text, without the Markdown, for a manuscript. The
page asks for them again only when what they rest on may have changed (another
study, a phase, an analysis, the production). `GET /api/methods` gives the
paragraphs as HTML and as plain text, and is answered beyond loopback like
`/api/report`. `fastmdxplora.report.document.methods_prose` is the one place
the report and the page take them from.

### The Agent and an AI app quote a study's methods

**`methods_of_study`, a tool for the Agent and for an AI app (`fastmdx
mcp`)**, gives a study's methods paragraphs as its report gives them, so an AI
model asked how a study was set up or analysed, or for a methods section,
quotes what was recorded rather than writing what is usual; the AI app's guide
says not to. A study of several runs is refused with a pointer to its
runs. What is read outside the study is held to the same rule as the rest of
the tools: a system prepared in a folder outside an AI app's workspace, or a
hosted GUI's, is refused rather than read (refusal code
`environment.workspace.outside`), and the GUI's `GET /api/methods` is held to a
hosted workspace too.

### A second registration of whether the Agent's looking helps

**`python -m fastmdxplora.validation.agent_looks_v2`**, registered in
`preregistration/agent-looks-v2.md` before any reply was seen, asks seven
questions no AI model can answer from memory: about four structure files made
from PDB entries at the start of the run (1L2Y trimmed to 12 residues, a 1UBQ
fragment renumbered from 201, 1AKE's chain A with its ligand renamed LG7,
1HHO's chain A alone) and settings that are not the defaults. Each request
asks for a closing `ANSWER:` line, and only that line is judged, so a range
no longer agrees because one of its numbers is near. The registration fixes
the software's answers, the tolerances, three predictions and a count of
answers that commit to nothing. The first registration's run agreed in every
reply in both arms, because its questions were within what an AI model knows.
`agent_looks.run` and `ask` take the judging rule as `judge_with`.

### The viewer saves a picture for a page

**The viewer's camera button saves the view at least 2,400 pixels across**, a
double-column figure (183 mm) at 300 dpi, whatever the size of the window: the
view is rendered once at that resolution and put back as it was. It was saved
as the canvas stood, about 900 pixels across on a laptop, a third of what a
journal asks for.

### The GUI meets WCAG 2.1 AA where an audit found it did not

**An accessibility audit of every page in every scheme** (axe-core 4.13, its
WCAG 2.0, 2.1 and 2.2 A and AA rules) found three things, now fixed, and it
finds nothing on the GUI now. The muted text of every scheme (the sidebar's
headings, the stages, labels, the viewer's keys) read at 3.6 to 4.5 to 1 on its
own grounds, under the 4.5 the standard asks of text: each scheme's
`--text-muted` is darker or lighter to at least 4.7 to 1 on all of its grounds,
and the browser test that measures every text in every scheme now holds text
to 4.5 to 1 and large text to 3 (it held everything to 3). The information
beside the viewer was a tab list of plain buttons: its tabs are tabs now, with
the chosen one selected, each with its panel, moved between with the arrow
keys, Home and End. The preview and the viewer are named pictures (`role="img"`);
their names were on elements a screen reader does not name.

### A large system plays in the browser

**Playback sends a large system fewer frames rather than more bytes.** The
viewer parses its playback, a multi-model PDB of about 81 bytes an atom, whole,
and the frames were capped at 200 whatever the system's size: a 50,000-atom
membrane system, solvent stripped and lipids kept, was some 800 MB, more than a
browser tab holds. Frames are now bounded by atoms times frames, a million at
most (`trajectory_playback.BROWSER_ATOM_FRAMES`): a protein of 5,000 atoms
still plays 200 frames, the membrane system 20, evenly spaced over the whole
run and never fewer than two, from a finished trajectory and from the live
snapshots alike. `--dashboard-max-playback-frames` says so.

### The GUI and an AI app start one study at a time between them

The GUI's **Run** now keeps the rule an AI app's `start_study` keeps: one study
runs in a workspace at a time, so each has the machine to itself and its
timings mean what they say. Both take the workspace's starting lock from the
check to the start, and both add the run to the workspace's list of runs
started there (`.fastmdxplora-runs.json`), so a window does not start a study
while an AI app's runs, or the reverse, and two never start at the same
moment. The GUI keeps the rule in the folder it was started in and the folder
it puts new studies in (never the home folder), so an AI app given either
takes turns with it. The lock is the operating system's, held for the process,
so one that crashed leaves none behind. A refusal names the study running and
who started it, before anything is written for the new run
(`environment.workspace.run_going`, `environment.workspace.run_starting`). A
run counts while its process still carries its command; a folder that cannot
hold the lock starts as before.

### `fastmdx agent model` chooses the Agent's AI model

**`fastmdx agent model`** says which AI model is in use and where its key is
read from, then chooses one, as `fastmdx agent set` did. The old name now
stops with one line naming the new one, rather than choosing an AI model or
being taken as a request for a study. Every message that told you to run it
says the new name.

### The Agent reads each mean as the report gives it

What the Agent is told a study found now gives each mean as the report and the
citations under its answer do: the standard error to two figures and the mean
to the same decimal place. To four figures each, an energy of -123,456.7 ± 12
kJ/mol read -1.235e+05, coarser than its own error, and a mean the person read
as 0.1120 ± 0.0020 nm the AI model read as 0.112 ± 0.002.

### An AI app reads the guides and each study, and offers four prompts

`fastmdx mcp` serves two guides as resources, **working with studies** (the
order of work, and what a mean, "not determined", "resolved" and a refusal
mean) and **the config language** (every setting, with what it does and its
default), and each study in the workspace as its record
(`fastmdxplora://study/<folder>`). Its prompts, offered by most AI apps as
slash commands, start a piece of work the way FastMDXplora does it: **design a
study**, **explain what a study found**, **why did a study stop?** and
**continue a study**, each with the AI app's model writing, the validator
judging and nothing run without your word; one about a study carries its
record, and continuing starts from the config that record gives.

### An AI app starts a study only from a checked file, with your go-ahead

`fastmdx mcp` offers **`start_study`** and **`stop_study`**. A study starts
only from a config file in the workspace, only while its `plan_id` is the one
`check_study` gave for the file as it is, never from one saying `agent:
autonomous` (that it runs unseen, where here it is shown first), only when no
other study is running there (found by each run's own record, wherever it is),
and never into a folder already used: the config's `output`, or a folder named
after the file beside it. A continuation runs in the study it continues. A
start is said once the run is going, and one that ends as it starts says so
with the end of its log. Where the AI app can put a form in front of you, you
are asked with the plan, the results folder and the time this machine is known
to take, and only a ticked **Go ahead** starts it (or stops one). The run is
started as the GUI starts it and goes on after the AI app closes.
`stop_study` stops only a run it can identify as the study's, at its next frame
with a checkpoint there; one that has not stopped when the GUI's Stop would end
it is ended, with what is left of its process group, by a watcher in a process
of its own (`fastmdxplora.stop_after`), so an AI app closed in the meantime
does not leave it going. A cancelled call starts and stops nothing.
**`fastmdx mcp --read-only`** offers neither.

### An AI app can ask the FastMDXplora Agent, when you ask for it

`fastmdx mcp` offers **`ask_agent`**, optional and listed last: the AI app's
model writes a study itself and the validator judges it, and the AI app is told
to use the Agent only when you ask for it. The Agent writes with the AI app's
model where the AI app lends it (sampling, in both eras of the protocol), so
nothing is paid twice; otherwise with the AI model `fastmdx agent model` chose,
on your own API key. A declined loan writes nothing and never falls back to
your key (`mcp.ai_model.not_lent`). Lent, what the Agent sends an AI model (its
instructions and the config language, with the request) goes to the AI app,
which may show it to you first; a call answered in rounds works each round from
what the first one read, so a running study's record does not move under it.
It is the Agent as the GUI has it, with the software's own tools to look with
and the validator as the judge. A study it writes comes back accepted, recorded
as the Agent's (`agent: assisted`, and in `agent_model` the AI model that wrote
it, as the AI app named it), saved as a new file headed by what was asked, with
its plan and `plan_id`; a question, an answer or an instruction comes back as
itself, and nothing is run. It can change a config (`config`), read a study's
record first (`study`), and say what it looked at; an AI app that asked for
progress is told each look as it is taken.

### An AI app can check and read studies: `fastmdx mcp`

**`fastmdx mcp --workspace DIR`** serves FastMDXplora to an AI app that speaks
the Model Context Protocol (an AI chat app, an AI coding tool, or an AI agent
your lab builds), on standard input and output, in both eras of the protocol:
per-request versions (2026-07-28) and the `initialize` handshake (2025-11-25
back to 2024-11-05). Its tools say what the software finds, in its words:
`inspect_structure`, `check_selection`, `preview_setup`, `check_study` (the
validator's verdict, the plan with defaults marked, whether this machine can
run it, and a `plan_id` for the exact file), `save_study` (a new file, never
written over, only once accepted, and recorded as written in an AI app,
`agent: assisted` with the AI app's name, unless it says otherwise or you wrote
it), `list_studies`, `read_study` and `compare_studies` (a difference marked
resolved only past twice its combined standard error, each mean given to the
decimal place of its error). Every path is read inside the workspace, every
file a config names included, and standard input and output carry the protocol
alone. A tool's refusal is coded `mcp.tool.refused`. How to give an AI app the
command, and what it can and cannot do: see [FastMDXplora from your AI
app](docs/mcp.md). The test suite drives the server with the protocol's own
client library in both eras (`mcp` joins the `[test]` extra for that).

### The Agent takes tools from outside

A package installed beside FastMDXplora can give the Agent tools of its own
under the **`fastmdxplora.agent_tools`** entry point, and a program can pass
them to one toolbox as `Toolbox(extra=...)`. Each is an `AgentTool` held to the
same rules as the Agent's own: it only looks, it cannot take a name already
taken, and one that fails to load is left out with a warning rather than
stopping the Agent. See [The FastMDXplora Agent](docs/agent.md).

### A hosted GUI can send a study to its service's compute

**`fastmdx gui --hosted --runs-url PATH`** adds **Run on a GPU** beside
**Run here** in the builder, and **Run it on a GPU** beside **Run it as it
is** for a config file. The first saves the config in the workspace, beside
the results folder it will write (`<folder>.yml`, never over an existing
file); both then open the service's page with the config and the folder
filled in, where the person confirms. The GUI starts nothing itself: the
compute is the service's. Only a path on the same site is accepted.

### `fastmdx resume` in a new container

**`fastmdx resume` no longer takes a new process for the run it carries on.** A
study stopped in one container and carried on in another met its old run's
record naming a process number that, in the new container, could be the
resume's own or its shell's, and the resume refused the study as still running.
A run's record now says which host and boot wrote it, a record from another is
not a live run here, and the resume never counts itself or the processes that
started it. The GUI no longer tries to adopt a run recorded on another machine.

### A budget works on a machine never measured

**`--budget-hours` no longer refuses every study on a machine without a stored
measurement.** It stopped after setup with "This machine has not been measured",
which a new container, a fresh cloud GPU or a new cluster node always is, and it
priced the platform "unknown", so a machine measured on CUDA was refused as a
different machine too. The study is now priced for the platform the simulation
phase will choose, and a machine with no measurement for it is measured on the
study's own prepared system, which covers PME and its force field, as argon did
not. Only a machine that cannot be timed at all stops for want of a number.

### A hosted GUI links back to its service

**`fastmdx gui --hosted --account-url PATH`** shows **Your account** in the
sidebar, linking to the service's own page for the person. Without it a
person inside the GUI had no way back to the service's pages, signing out
included. Only a path on the same site is accepted.

### A residue of an ion's name holding several atoms is a question

**A copy of an ion's name with more than one atom in it is no longer kept as
one ion.** A residue named ZN holding two zinc atoms, coordinated by the
protein, was written into the structure as it stood, where no force field
template matches it; from a local file it was sent for chemistry instead, with
advice to fetch `ZN_ideal.sdf`. Setup now stops and names the residue and its
atoms, since which ions they are is not the structure's to say. Such a copy
away from the protein is discarded, as before.

### A dry run says what each run will do about setup

**`--dry-run` no longer lists setup for runs that prepare nothing.** A run
whose `setup_from` names a prepared system simulates that system, and umbrella
windows prepared alike share one preparation, but a campaign's dry run listed
setup for every run. It now leaves setup out where it is skipped and says why:
the system that will be simulated, the shared folder the windows' system is
prepared in, or that `setup_from` names a folder with no prepared system in it
and the simulation will refuse. Umbrella windows are no longer warned that each
will solvate a box of its own.

### A seeded umbrella window finds its setup record

**The windows of an umbrella study seeded from a pull find their setup
record.** A seeded window simulates its seed, a copy of the prepared system with
a starting state and no setup record, and it named the seed as the system it
simulated. The report, re-analysis and the ligand's chemistry then found no
setup record for the window. Each seed now records the preparation it was
taken from (`seeded_from.json`), relative to itself and by the SHA-256 of its
`system.xml`, and the setup record is found through it, also after the study
has moved. A different preparation at that place is refused, as for any run.

### A shared umbrella system is reused only when it is checked

**An umbrella study run again no longer reuses a shared system it cannot
check.** A shared system prepared before `prepared_for.json` was written was
reused with a warning, whatever it had been prepared from. It is now checked
against its own setup record, and one with neither record is refused with the
new code `setup.prepared.unverifiable`. The structure is identified by the
SHA-256 of its file as well as by its path, so a structure edited in place is
another structure, and the same file under another path is the same one.
`--force-overwrite` prepares the system again, as before.

### A fetched study finds the prepared system it was sent with

**`fastmdx remote fetch` ties a study back to the prepared system it was sent
with.** A study given `setup_from` travels with the prepared system under
`inputs/<name>` and records that name, which means nothing on this computer, so
a study fetched back found no setup record for re-analysis or the report, and
fetch said nothing. The job now records where each input was sent from, fetch
writes that beside the results as `fetched.json`, and the prepared system is
found there, checked by the SHA-256 of its `system.xml`. Fetch names any run
whose prepared system is not on this computer or has been prepared again since.

### CHARMM36 membranes take their lipids from `charmm36.xml`

**A membrane built with a CHARMM36 force field list lacking lipid templates
now gets them.** The lipid fallback named `charmm36/waters.xml`, which OpenMM
does not ship, so such a list was refused over a file that does not exist.
CHARMM36's lipids are in `charmm36.xml`, which is what is added now, and the
lipid's template is checked to be there once any file is added, rather than
failing later at the residue template.

### Every bilayer OpenMM builds gets the membrane barostat

**DMPC, DOPC, DPPC, DLPC and DLPE membranes are now coupled as membranes.**
OpenMM names the lipids it builds by its patches' three-character names
(`DMP`, `DOP`, `DPP`, `DLP`, `POP`), and the check that chooses the barostat
knew only `POP` and the full names, so only POPC and POPE bilayers got the
membrane barostat; the others were coupled isotropically, which squeezes the
bilayer and gives the wrong area per lipid. The crash diagnosis and the
default bilayer of a `membrane_depth` coordinate missed the same lipids. All
three now read one list (`fastmdxplora.lipids`).

**A soluble protein with pyrophosphate bound is no longer coupled as a
membrane.** `POP` is OpenMM's name for POPC and the PDB's code for
pyrophosphate, and one residue of it was enough to choose the membrane
barostat. A system is now a bilayer when it holds at least 20 lipids.

### A membrane protein is placed before its bilayer is built

**The protein is oriented and centred for the bilayer, by a fit checked against
OPM.** OpenMM builds the bilayer in the xy plane at z = 0 and takes the
protein's frame as it is. Nothing centred it, so the bilayer sat at z = 0 of
whatever frame the file was in, and `membrane_orient` rotated a structure by
its longest axis and centred it on its centroid, which is wrong for anything
with a soluble domain: a GPCR with a fusion partner or a G protein. The
membrane normal, centre and hydrophobic thickness are now fitted from where
the protein's lipid-facing surface is apolar. Across 65 membrane proteins in
OPM (170 fits from random starting frames, 25 proteins held out) the fitted
normal came within 21° of OPM's every time and 3 to 4° at the median, and the
centre within 0.1 nm at the median. A structure that is not a membrane protein
is refused (`setup.membrane.no_belt`), and one lying at an angle to z with
nothing said about it is refused with the angle stated. Copies of one chain
are compared by the symmetry that relates them, which in one bilayer turns the
normal onto itself: the old test compared each copy's longest axis, and
refused a porin trimer, whose monomers are as wide as they are tall.

**An OPM file is recognised and keeps its frame.** Its membrane marker
pseudo-atoms were read as a molecule to parameterise; they are now taken out,
and OPM's orientation, centre and published thickness are used.

**`membrane_center_z_nm`** places the bilayer in a structure oriented
elsewhere, with `membrane_orientation_checked: true`.

**The setup record says how the protein was placed and what was built**, under
`bilayer`: the placement, the fitted thickness, the tilt of the input, the
rotation, the number of lipids in each leaflet and the box. The methods
paragraph says the same, instead of describing a dodecahedron box of water and
an isotropic barostat, and the simulation record names the barostat.

**Advice before a membrane run:** a bilayer below or within 6 K of its lipid's
main transition (DPPC at the default 300 K is in the gel phase's range), and
NPT equilibration under 1 ns, which is short for a bilayer's area to settle.
The box-too-small advice no longer fires on a membrane's rectangular box.
Setup says what it is doing while OpenMM packs the bilayer, which reports
nothing for minutes, and names a component the force field cannot describe
there as it does during solvation. A four-site water given with a membrane is
refused in words; it failed inside the packing with OpenMM's advice to call a
Modeller method.

### The bilayer is measured

**`area_per_lipid`, `bilayer_thickness` and `lipid_order`** measure the
bilayer itself, and run automatically wherever there is one: the area per
lipid with the protein's cross section in the hydrophobic core taken out, the
phosphate-to-phosphate thickness, and the deuterium order parameter S_CD of
every acyl-chain carbon by chain. They are what a membrane run is checked
against before anything about the protein in it is believed. The bilayer
centre is found across the periodic boundary, lipids are assigned to leaflets
every frame, chains are found from the bonds so any force field's naming
works (AMBER's split head and tail residues included), and lipids that do not
form a bilayer normal to z are refused rather than measured. A new page,
`docs/membranes.md`, covers the lipids and their transition temperatures,
placement, equilibration, and what to compare the bilayer against.

### Found running a membrane dimer end to end

**`order_parameters` saves a homo-oligomer's values.** Copies numbered alike
come back as a table naming the chain, and saving that as numbers failed, so
the order parameters of every symmetric dimer were computed and lost.

**`end_to_end` measures each chain where the selection spans several.** It
refused a selection of several chains unless `by_chain: true` was set, so the
default plan failed on every multi-chain protein. `by_chain` now defaults to
true: one distance per chain, as a table naming each chain, and one column as
before for a single chain. `by_chain: false` still refuses several chains
rather than measure from one chain's start to another's end.

**A production run no longer prints a line of MDTraj's source.** Its reporter
for a saved subset hands the DCD writer double-precision coordinates and the
writer warns about the cast, at the start of every run that leaves the water
out, which is every run by default.

### A Config with `system:` is told the key is `systems:`

**A Config naming its structure with a top-level `system:` is answered with the
key it wants.** `explore` said "explore requires a system", which reads as
though the file had not been read, and the per-phase commands said "`systems`
must be a non-empty list of mappings". Both now show the value given as
`systems:` with one `- system:` entry.

**`OrientationWarning` is deprecated.** Nothing raises it since the orientation
check became a fit; importing it still works and says it will be removed in
3.0.

### A run asked to stop ends on a frame

**SIGTERM or Ctrl-C during production ends the run where it can be carried
on.** A scheduler, a cloud provider taking a machine back, a container
platform and the GUI's Stop button all send SIGTERM, and the run ended at
once, keeping only its last interval checkpoint, so up to
`checkpoint_interval_steps` of production were run again by `fastmdx resume`.
Now the run steps on to its next frame, writes a checkpoint there, and ends
with a refusal marked retryable (`simulation.run.stopped`), which `fastmdx
resume` reads as an interruption; the joined trajectory keeps its spacing. It
does so when the next frame can be reached within 20 seconds, inside the 30 or
so a scheduler allows before it kills; `FASTMDX_STOP_GRACE_SECONDS` sets the 20.
A second signal is obeyed at once. The GUI's Stop waits for it rather than
killing the run after five seconds.

### `fastmdx resume` carries on a study of several runs

**A sweep, several systems or an umbrella study's windows are resumed by one
command.** `fastmdx resume` refused a study of several runs, whose runs had to
be resumed one by one, and nothing then rebuilt what the study says across
them. Now each run that started is carried on as a study of one is, each that
never started is run, the runs share out the workers and devices the study
asked for, and the aggregate, an umbrella study's free energy and the
comparison are rebuilt. A structure the study named by a relative path is found
beside the study's folder. A study any run of which is still going is refused.

### A study run without OpenMM names what is missing

**Setup that prepared no system is no longer shown as complete.** Without
OpenMM or PDBFixer, setup still reads the structure and records its heterogen
decisions, and the record still says it finished, since leaving an optional
backend uninstalled is a choice. On screen it now ends with a warning, "setup
finished without preparing a system", where it said "setup complete" over a
folder with no `system.xml`. A sequence given as the system is shown the same
way.

**The simulation names the missing package.** It said "No setup outputs found,
run setup first" before naming OpenMM, sending somebody to rerun a phase that
would stop in the same place. It now says only what is missing and how to
install it.

**The advice for analysis alone works.** It said `--include analyze report`,
which the plan refuses (`analyze` is the command; the phase is `analysis`). It
now says `--include-phase analysis report`. The message also reads "OpenMM and
PDBFixer" and "it is" for one package.

### A study carried on after a stop is finished

**A second `fastmdx resume` of a study carried on after a stop has nothing to
do.** The study's Manifest kept its simulation phase as it had stopped, beside
the analyses of the joined trajectory, so a second resume read a study still
to carry on and tried to join the stopped piece again, which the join refuses:
"Segments [0] did not finish". Once production is carried on and joined, the
phase says so, with the segments and frames joined, and keeps the stop it came
back from as `carried_on_from`. Found resuming a stopped study of several runs
twice.

### A study's resolved config runs again

**A `resolved_config.yml` fed back is no longer refused.** It records the
force field as asked (`forcefield: auto`) and the files that became
(`force_field: [amber14-all.xml, amber14/tip3p.xml]`), and says it can be fed
back to reproduce the study; fed back, setup refused it with "Specify either
`forcefield` ... or `force_field`, not both". A list that is exactly what the
name resolves to is now read as the name, which also decides the cutoff and
whether a ligand can be parameterized, as it did the first time. A name and a
different list are still refused. Found when a resume had to start a stopped
run again from its setup.

**A run started again by `fastmdx resume` says how it ended.** Where
production had not begun, the study is run from its start; it was reported as
done whatever became of that run, so one that failed again came back as
carried on. Its structure is also found from the study's folder outwards, so a
run of a campaign finds a structure named relative to where the study was
started, wherever the resume is run.

### A study of several runs stops as one

**The GUI's Stop reaches every run of a parallel study.** It signals the
process it started, which for a study running its runs in parallel is the
parent, and the workers never heard it: they ran on until the GUI gave up
waiting and killed the parent, and were left running with no one watching.
The parent now passes SIGTERM on to each worker (Ctrl-C reaches them from the
terminal), and the GUI ends whatever is left of a run it had to kill.

**A worker stopped outside production ends its run with a record.** It died,
and a worker dying breaks the pool, so every other run lost its result with
it. The phase it was in now ends with the retryable refusal
`simulation.run.stopped`, and `fastmdx resume` runs that phase again. In
production the run ends on a frame, as before.

**A stopped study starts nothing more.** Run one at a time, a study stopped in
one run went on to the next. Now no further run starts, each run not started
says so, and the study ends with "Batch stopped" and the one command that
carries all of it on. A second SIGTERM within two seconds of the first, as
when one is sent to the process group and passed on by the parent too, counts
once; a second Ctrl-C still means stop now.

**A run being carried on shows its progress.** The study's progress line read
each run's status from the run's own folder, which a run being carried on no
longer writes, so it stood at the step where the run had stopped.

### Metadynamics on a distance runs on a grid

**A bias on `distance` or `ligand_distance` is kept on a grid.** Only
torsions were gridded, because PLUMED stops a run whose variable leaves its
grid and a distance was taken to have no ceiling, so every distance study ran
on the hill sum, whose cost per step grows with every hill: on one torsion
run the slowing over its first 8,000 hills puts 100 ns at about 19 hours,
against about 7 on a grid. A distance does have a ceiling, since PLUMED
measures it by the minimum image: the farthest vertex of the periodic cell's
Voronoi cell (half the diagonal of a cube, the image distance over the square
root of two for the rhombic dodecahedron studies are built in). The grid runs
from 0 to that, a tenth larger to cover any growth of the cell, taken from the
cell equilibration leaves when the bias goes on.

**So are `angle` (0 to π), `q` (0 to 1), `coordination` (0 to its number of
pairs) and `membrane_depth` in a rectangular cell (half its height either
side, a tenth larger).** Each bound is one the variable cannot cross. A grid
over two million points is left out; `ligand_rmsd` and `radius_of_gyration`
have no bound and stay on the hill sum. Checked with PLUMED 2.9 on each
variable: the variable never left its grid, and the bias on the grid matched
the hill sum to 0.0005 kJ/mol over 3,000 depositions.

### An umbrella study sets its own resample count

**`bootstrap_resamples` in the umbrella block.** The resamples behind a free
energy's interval, and a binding free energy's, were fixed at two hundred for
every study: on seventeen windows the curve took 0.04 s and its interval
13.6 s, and a study of thirty-five windows spent minutes before any curve could
be looked at. A study now sets the count: fewer for a quick look, more for a
figure, 0 for the curve with no interval. Two hundred stays the default, and
the count used is recorded in `pmf.json`. A value that is not a whole number
of 0 or more is refused.

### Every step's explanation reaches the person

**The seven explanations nothing printed are said beneath the step they
explain.** Why heterogens are classified, beneath the decisions; why a
ligand's chemistry is looked up, and why it needs parameters of its own, where
setup takes them; why the solute is held while the water settles, as
equilibration starts; why a bilayer's pressure is coupled in its plane and
along its normal separately, where that barostat goes on; why a mean is given
with the independent samples it rests on, beneath the analyses; and why
interactions are typed rather than counted, after the interaction analysis.
Each was written and none reached anyone.

**`minimize` and `production` cite what is worth reading**: Braun et al.
(LiveCoMS 2019) on preparing a system, and Grossfield et al. (LiveCoMS 2018)
on what a trajectory supports. The ligand parameters text no longer says
OpenFF makes them whatever force field was chosen.

### A report names the software that produced each phase

**The Methods and Reproducibility sections no longer credit the installation
that wrote the report.** A study simulated under one release and analysed or
reported again under another was said to have been set up, simulated and
analysed with the later one, and the libraries named were those installed
where the report was written. Each phase's own record is now read: "System
setup and simulation were performed with FastMDXplora 2.5.4, and analysis with
FastMDXplora 2.5.8", with a library whose version differs between phases given
by phase. A system prepared by another study (`setup_from`) is credited to
what that study recorded. A run that recorded nothing says so.

**The Manifest records what computed the charges and the bias.** Beside the
Python packages, each phase's `environment` now names the AM1-BCC charge
program (`am1bcc`: AmberTools or OpenEye) with AmberTools' version, and
PLUMED's version, read from the conda environment. Neither is a Python module,
so nothing recorded which build ran. pandas and matplotlib are recorded too.

### A binding free energy says where its reference state does not hold

**An umbrella study along `ligand_distance` now measures, from its windows,
four things the standard-state conversion rests on.** Each is recorded under
`binding.reference` in `pmf.json`.

- The ligand must be free on the shell (or the cone's cap) where the curve is
  read as bulk. Where protein occupies part of it, the number is withheld with
  the radius, the open share and what it would cost (`kT ln(1/f)`), measured
  against the tail's own 0.6 kJ/mol.
- In a system with a bilayer and no cone, the number is withheld, since bulk
  is a slab of water.
- A warning names any window whose ligand sits where the bound state has
  backbone, since the pull went through the protein there.
- A warning names any window whose ligand turned too slowly for its
  orientation to be sampled.

**The binding free energy is printed.** It was written to `pmf.json` and
said nowhere. The console now gives the number with its standard error, or
why it was withheld, and each warning.

### An umbrella window runs again in place

**`fastmdx explore --config study.yml --rerun-window 9`** runs window 9 again
in `runs/window-09`, with whatever the Config now gives it (a stiffer spring in
its place in the `force_constant` list, a longer run), keeps every other
window, and recombines the free energy from the whole set. The earlier run is
moved to `superseded/`. From Python, `explore(rerun_windows=[9])`. Before, a
study that refused over one window could only be run again whole, or as a
subset config that renumbered from `window_00`.

**A free energy is no longer recombined from windows that ran otherwise.**
Each window is unbiased with the centre and spring the Config gives it, and a
Config edited after the windows ran recombined them with the new ones,
shifting the curve with nothing to show it. Each window's own record is now
compared with the Config, and a window that differs is named instead.

### A failed study raises, when asked

**`explore(check=True)`** raises `StudyFailed` if any run failed, instead of
returning the failure among the results; **`RunResult.raise_for_status()`**
does the same for one run. The exception's refusal is the failed phase's, so
`exc.code` is what that phase recorded; `exc.failed` holds every run that
failed and `exc.results` everything the study returned. A script that did not
look at the results carried on as though a failed study had succeeded. The
default is unchanged until the next breaking release, when a failure will
raise by default.

### The GUI runs a study once, and CI runs supersede only their own kind

**`python -m fastmdxplora` runs the `fastmdx` command**, and the GUI starts
every study that way. It used `python -m fastmdxplora.cli.main`, which the CLI
package had already imported, so Python ran the module a second time as the
program, with every class in it defined twice, and a RuntimeWarning opened
every GUI-started run's log.

**A CI run cancels only a run of the same kind on the same branch.** A push
followed by `gh workflow run` cancelled the push's run with the one just asked
for, and a push near 03:00 cancelled the nightly corpus run.

**The container's build check names OpenMM's release and commit apart.**
OpenMM reports a release build as `8.4.0.dev-4768436` (its `release` flag is
never set), which read as an image carrying a development build.

### The equilibration log is closed when production begins

**A run no longer keeps `equilibration_energy.csv` open after it ends.** The
log was taken off the simulation when production began and "closed" through a
`close()` that OpenMM's reporter does not have, so the file stayed open until
the reporter was collected: one open file for every run of a study run in one
process. The suite, which was thought to need more than 1,024 open files,
passes in two halves at a limit of 1,024 with at most 69 open at once.

### A charged ligand's binding free energy says what the box does to it

**An umbrella study along `ligand_distance` now says when the ligand carries a
net charge.** Nothing corrects the free energy for the periodic box: the
ligand and the receptor interact with each other's images and with the
background that neutralises them, and to leading order that shifts the curve
by `k q_L q_R / eps * 2 pi (r_u^2 - r_b^2) / (3 V)` between the bound state and
bulk. The warning gives both charges, read from the prepared system, the
number for the study's box with water's dielectric constant, and the ions
there to screen it; `binding.reference.charge` in `pmf.json` records them. A
+1 ligand and a +6 receptor in a 190 nm^3 box, 0.9 and 2.9 nm apart, come to
about 0.9 kJ/mol. Averaged over directions, the estimate agrees with a direct
Ewald sum to within 5%.

### The molecule viewer and the charts are tested in a browser

**Stepping a frame in the viewer shows the next frame.** With Follow ticked,
as it is by default, the first press of the viewer's next-frame button loaded
playback at the newest frame, and "next" from there went nowhere; the
transport's own buttons stopped following and these did not. Stepping a frame
now stops following, as choosing a frame anywhere else does.

**`molecule-viewer.js` and `charts.js` run in CI.** Nothing had run them: the
browser tests covered the frame, the composer and the run builder, and every
check on the viewer read its source for a string. They are now driven in
Chromium on a study with a protein, a ligand, water, ions, a trajectory and an
energy log: the structure drawn without solvent, the water toggle, every style
and ligand control, playback stepping with the atoms moving, water as an
overlay during playback, and the charts' values and drawing, with any page
error failing the test. Every job also checks that each GUI script parses,
with Node.

### A ligand that leaves its site is said to, and its RMSD has no mean

**`ligand_rmsd` now measures the ligand's distance to the site it started in.**
Followed across the periodic boundary, as it has to be, a ligand that has left
has an RMSD that is the length of a path through solvent, growing without
bound however long the run, and its mean was reported as though it were a
pose. The closest heavy-atom distance to the site (the protein heavy atoms
within 0.5 nm of the ligand in the reference frame), by minimum image and so
bounded by the box, is now written to `ligand_site_distance.dat`. Where the
ligand is away from the site (no heavy atom within 0.6 nm), the findings say
from when and for what share of the frames, the figure shades those frames,
and no mean RMSD is given.

### A cached ligand is handed on with its hydrogens

**A component read from the chemistry cache without hydrogens is now
completed on disk.** Hydrogens were added to the text and the atoms counted
in it, but the file handed to the ligand path was the cached one as it was,
so a copy cached without them reached the force field as a bare heavy-atom
ring: benzene as a radical. The completed text is written back to the cache
whenever hydrogens were added.

The preparation of a ligand found in the structure (fetched, completed,
written per copy, and cached for the next study) and what setup says about
its source and parameters are now tested without the network. They were
covered only by the tests that reach RCSB.

### The package links the release's documentation

**PyPI's Documentation link now opens `/en/stable/`**, built from the newest
release tag, instead of `/en/latest/`, which is `main` and can describe
settings the installed release does not have.

### The report's analysis figures open from the report

**`report.md` now links each analysis figure from its own folder.** The report
is written in `report/` and linked the figures as `analysis/rmsd/rmsd.png`,
which is where they are from the study's root. Markdown resolves a link
against the file's folder, so a viewer showed a broken image for every
analysis, the PDF (rendered from `report/` as well) left them out without a
word, and the GUI's Report page asked for `report/analysis/...` and got a 404
for each. Only the summary figure, written in `report/`, ever appeared. The
links are now `../analysis/...`, worked out from wherever the report is
written; the reweighting figure had the same fault.

The captions read `rmsd` and `cluster: kmeans` rather than repeating the
analysis's name after a dash, and the default title is
`FastMDXplora Study: <system>`.

### Every scheme can be read

**Paper's cards are light.** The scheme redefined the ground and the text and
left the cards at the dark scheme's colour, so every card on a Paper page was a
near-black slab with near-black text on it: the health headline, the figure
captions and the chart titles measured 1.1 to 1.6 to 1. The status colours are
now shades of the same hues that read on white, and they reach the status
tokens, which were resolved on the root element with the dark scheme's
values; the scheme is now set there. The live charts draw in the scheme's
colours and redraw when it changes, where they had drawn the dark scheme's
grey axes on white.

A first visit takes the system's light or dark setting; a scheme chosen in the
settings is kept as before. Stages a run did not do are struck through rather
than faded to half opacity, and the viewer's frame label stays dark over a
white viewer background. Ten stylesheet rules named colours that were never
defined, and fell back to fixed dark-scheme values; they use the scheme's.

Each page is now opened in each scheme in a browser, and every piece of
visible text is measured against what is behind it: anything under 3:1 fails.

### A figure's caption gives the figure's number

**The captions under the analysis figures, and the dashboard's table, now give
the mean each analysis settled on.** They gave the mean of every row of the
data file, equilibration included, under a figure giving the mean after
equilibration with its error: an RMSD card read "avg 0.0157" beneath "mean
after equilibration 0.01297 ± 0.0021 nm". A caption now reads "mean 0.0130 ±
0.0021 nm after equilibration, 21 independent samples", to the precision the
error allows, and adds "too few to measure" under ten independent samples. A
series too short against its own correlation time says so in its caption and
its table row, where both had read as measurements. On a biased run a caption
gives the reweighted mean, or says there is no unbiased one. A study analysed
before findings were recorded keeps the plain mean, called "mean over all
frames"; RMSF's is "mean over residues".

### The Overview's preview shows the molecule

**The structure preview on the Overview is no longer a black box.** It framed
the prepared system when the page opened and kept that camera for every frame
after it, which is right for frames of the same system in the same place. The
engine writes its frames about its own origin, several nanometres from where
setup centred the system, so a finished study opened with the preview looking
at empty space. A camera that no longer frames the structure is set again; one
that does is kept, as before.

A peptide of fewer than eight residues is drawn with its atoms as well as its
cartoon, which has nothing to shape a ribbon from at that length. The viewer's
label named a live frame by its step, as "frame 6000" of a run that had written
a hundred, and flipped between that and the count of frames written as the two
updates arrived; it now reads "step 6,000".

### The frame gives the page the room it needs

**The GUI's page gets the width.** Opened on a finished study at 1440 by 900,
the log took a fixed 560 pixels on every page and left the page 640, and the
viewer's canvas got the 240 its information pane left over. The log is now
420 pixels wide until dragged, open while a study runs and closed once it has
finished, until it is opened or closed by hand, which is remembered. The
viewer's layout follows the width of its page rather than of the window: the
canvas takes the page, and the information pane goes beneath it when the page
is narrower than 900 pixels. The canvas is as tall as the window allows.

**The navigation is grouped and cannot be cut off.** The study's pages come
first (Overview, Viewer, Analysis, Report, Files), then the two ways to start
another (Agent, Config), under headings, and the block sits above the study's
progress: below it, a 900-pixel window hid "Files" under the settings trigger.

**A phone shows the page.** At 390 pixels the sidebar and the log each took
the screen. The study and its pages are now a bar across the top that scrolls
sideways, the log is closed, and the page is the screen.

A finished study no longer offers "Pause" (updates of a run that has ended),
and its last frame is marked "LATEST" rather than "LIVE". The study is named
by its structure file, "tri-ala" rather than the file's path, which stays on
hover. Simulated time reads "0.012 ns" rather than "0.012000 ns".

### An analysis is drawn from its numbers, and a point opens its frame

**The Analysis page draws each series from its data.** It showed each analysis
as the figure it wrote, a picture from which neither a value nor the frame
behind it could be taken. RMSD, radius of gyration, hydrogen bonds, SASA,
native contacts, ligand RMSD and RMSF are now drawn from the file the figure
was drawn from, with the frames the analysis left out as equilibration
shaded, and the mean of the rest with its error, or with no band where the
run is too short for one. Pointing at the line gives the value, the time and
the frame; the arrow keys move along it. The figure, drawn at publication
settings, is one click away on each card.

**Choosing a point opens that frame in the viewer**, when the trajectory
analysed is the one the viewer plays, and choosing a residue of the RMSF shows
that residue in the structure, drawn and labelled. A point's frame is worked
out as the analysis loaded the trajectory, with its stride and first frame,
and its time as the loader set it. A series longer than 4,000 points is
thinned evenly for drawing.

The Analysis page is drawn again only when its content changes; every poll
had replaced the cards and reloaded each figure.

### The Agent says what it can be asked

**The Agent's page opens on what can be asked of it.** It opened on an empty
thread reading "Nothing yet. Say what you want to run.", with no word of what
the Agent does, whether a model was set, or that it could be asked about the
study already open. It now offers questions about the open study (what it
found, whether the run is long enough, what would strengthen it) once the study
has run, and three studies to start: a protein in water, replicas compared, and
a binding free energy. A suggestion fills the composer rather than sending, so
it can be changed first. The page says what the chosen mode does, and where no
model is set, says so beside a button that opens the settings.

### The Overview's numbers say whose they are

**The atom count on the Overview is the system simulated.** It gave the
trajectory's count alone, 47 for a peptide simulated in 6,560 atoms of water,
beside a report saying 6,560. The card now gives the simulated system and what
the trajectory kept of it ("6,560, simulated; 47 kept in the trajectory"), and
the statistics table's row is called "Atoms in the trajectory".

**The live charts' axes do not go below zero for a quantity that cannot.** The
axis was the series with a margin either side, so the speed chart of every run,
whose first sample is 0 ns/day, was labelled -0.381. The phase and statistics
tables on the Overview, which had no style of their own, are laid out as
tables: headings over their columns, numbers aligned.

### The viewer's label and the preview's caption say only what is known

The viewer's label left a field with nothing in it as a dash, so a structure
with no run behind it showed a frame, an age and a simulated time with no value
in any of them; such fields are no longer shown. The Overview's preview said "The newest frame, as
it is written." under a study that had finished, and now says "The last frame
the run wrote." once the run has stopped. The BibTeX entry on the Cite page
wraps inside its card, where it ran out of it.

### An Agent's config is said as a plan

**The Agent's reply says what its config will do.** It showed the refusals the
Agent worked through and a row of buttons, and what it had written was behind
"Show the config", as YAML: that it would run for 2 ns because no length was
given, or build a dodecahedron, was learned by reading the file. The reply now
says it in lines, before anything runs: the system, force field, solvent,
conditions, equilibration and production, any umbrella windows, metadynamics
or pulling, replicas and other swept values, the analyses and any ceiling on
cost. Each takes the value the run will take, and those the config does not set
are marked as defaults. The lengths are resolved by the runner's own function
and the umbrella windows by the umbrella module's, so the plan cannot say
something the run would not do. A conversation reopened shows its plans again.

### The viewer answers the keyboard

Every control in the viewer was a button to find and click, so stepping
through a trajectory was a click per frame. Space now plays and pauses, the
arrow keys step a frame (ten with Shift), Home and End go to the first and last
frames, R centres the structure and F fills the screen. The keys work only on
the viewer's page and never while something is being typed, and are listed
under the page's title.

### A box grown for its cutoff has the ions it should, and a small solute gets one

**A box re-solvated to clear the cutoff no longer keeps the first attempt's
ions.** Where the box first built was too narrow for the cutoff, setup deleted
its water and solvated again with more padding, but the ions that attempt had
added stayed: they counted as solute, so the next box was sized by where they
had happened to land (the same study came out 2.28, 2.36 and 2.53 nm at its
narrowest), and they stayed in the system beside the second attempt's own. A
tripeptide at 0.15 M had 3 ion pairs where 2 were due. A retry now starts from
the solute as it was before any water. Studies whose setup log says
"Re-solvating" were prepared with the extra ions.

**The padding added is worked out from OpenMM's own sizing.** OpenMM sizes a
padded box as the solute's bounding sphere plus the padding, counted once, or
twice the padding for a solute smaller than that. The growth took the width to
rise by twice the shape's factor per nanometre of padding, which holds only
while the padding sizes the box; for any solute that sizes it the width rises
by half that, so the growth undershot by half and three attempts left the box
under the margin it aimed for. The rule is now applied directly and checked
against the OpenMM installed.

**A small solute is prepared with the defaults.** 1.0 nm of padding in a
dodecahedron with a 1.0 nm cutoff needs 1.56 nm of padding for a peptide of a
few residues; setup added at most 0.5 nm and failed with a message calling the
box's narrowest width its edge. Where the padding sizes the box, the box grown
to is the smallest the cutoff allows for any solute that small, and it is grown
to whatever the amount. Where the solute sizes it and more than 0.5 nm is
needed, setup stops adjusting as before, and the refusal that follows names the
padding that would run, for this shape and for a cube, and calls the box's
narrowest width what it is. The padding used is recorded under
`resolved` and the methods give it. They also say what padding measures: the
least distance between the solute and its nearest periodic image, which the
setting's description had called the distance to the box's wall. The builder's
advice uses the same rule and says whether setup will grow the box or refuse.
The guardrail corpus's box case now builds its box as OpenMM would, where it had
made the box a fixed fraction of the padding; its outcome is unchanged.

### A budget prices a study of several runs, all of it

**`budget_hours` no longer refuses every umbrella study, replica sweep and
campaign.** The staged route prepares a study, reads the particle count setup
recorded and prices the rest; it read the count from `setup/` beside the study,
which only a study of one run has. A study of several keeps each run's system
under `runs/<id>/` and an umbrella study's shared one under `shared_setup/`, so
setup ran and the study stopped with "Setup finished without recording how many
particles the solvated system holds", and `--autonomous`, which requires a
budget, could run none of them. Each run is now counted where the batch layer
prepares it, and the estimate is the sum over the runs, each window with its own
equilibration, plus the pull that seeds an umbrella study's windows where it
asks for one; the refusal says how many runs it priced. Each run then simulates
the system prepared for it.

**An umbrella study asked only to prepare prepares the one system its windows
share.** `include_phase: [setup]` prepared a system for every window, a box of
water per window, which is what sharing exists to prevent; and a study naming
`setup_from` whose windows are seeded from a pull began the pull, hours of
simulation, when it had been asked only to prepare.

### The test suite keeps to settings of its own

**Running the tests no longer leaves the machine measured as something it is
not.** A test recorded a calibration in the real settings directory, so a
workstation that had run the suite was measured as a CUDA machine doing a step
of 30,000 particles in 8.4 ms, and every budget and time estimate there was
priced on that. The suite now gives itself a settings directory and a cache
for the session, and each test a settings directory of its own, so the
person's calibration, chosen model, remote machines and fetched chemistry are
left alone. Delete `~/.config/fastmdxplora/calibration.json` on a machine that
has run the suite before and has not been measured since, or measure it again.

### The builder says what setup will build, and how long it will take

**Under the structure, while the settings are open,** the builder now says what
setup will build from it: about how many particles, in a box of what shape and
width, the padding setup will grow it to where the cutoff needs more (or that
setup will refuse it), the solute's residues, atoms and net charge, the ligands
kept, the water and the ions; how long the study will take on this machine,
every run of it, where the machine has been timed; and what is worth knowing
about the structure under these settings, each with a button that opens the
setting it is about. It is said again half a second after a setting changes.
The box, the count and the time had been learned from setup's log, minutes into
a run.

It is worked out, not built (`fastmdxplora.setup.estimate`). The solute is
counted from its residues' templates, hydrogens, missing atoms and the gaps
setup builds included, in the biological assembly setup will build, copies
from symmetry operators included; the box is OpenMM's rule and setup's growth
for the cutoff; the water is OpenMM's pre-equilibrated box less the volume
within 0.40 nm of the solute's atoms and what the cell's faces lose, both
measured on OpenMM's own builds; the ions are OpenMM's count for that water.
Against the setup phase it came within 1.8% on adenylate kinase (20,223
particles) and 3.0% on haemoglobin built from its symmetry operators (35,630),
and the tests hold it to the setup phase's own record of a decapeptide and a
tripeptide. `POST /api/preview-system` answers on this machine only, and a
PDB identifier is fetched once and kept.

### The Agent's plan ends with what the study would build and cost

**A proposed Config's plan now ends with the system setup would build and the
time here:** about how many particles in what box, the padding grown for the
cutoff where it would be, and how long the study would take on this machine,
every run of it, where the machine has been timed. The page asks for them once
the builder holds the proposal, as the builder's preview does, so a structure
named by its identifier is fetched once and the reply does not wait on it. A
proposal that prepares nothing, or whose structure cannot be read, ends where
it did.

### A study of several runs gives each run's mean with its error

**The report page of a study of several runs, before the comparison is
written, now gives each finished run's mean with its standard error and its
unit, and marks a mean the analysis said is not a measurement.** It read an
`uncertainty` and a `unit` that no analysis writes (its test's fixture had
written them, and the analyses write `standard_error`), so every mean stood
bare, and a series too short to measure stood among the results as though it
were one. The table now says the means are over the frames after
equilibration.

### The builder's estimate leaves out what setup discards

**The estimate of what setup will build no longer counts the heterogens setup
discards by name**: under `heterogens: auto`, the crystallization additives
(glycerol, sulfate, phosphate, buffers) and the salt of the liquor, keeping of
the ions only the metals that sit in sites, as setup does by their
coordination. Haemoglobin's phosphate had been listed among the ligands kept.

### Runs are compared on their equilibrated means, with their errors

**The comparison of a study's runs now uses the mean each run's analysis
recorded, over the frames after equilibration and with its standard error**,
where it took the mean of every frame, equilibration included, and gave none.
The trend plots carry the errors as bars; the report calls a difference
between the ends of a sweep a trend only where it is more than twice its
error, and says where the runs do not tell the ends apart, where it had said
"increases" or "decreases" whenever two numbers differed. A mean a run said is
not a measurement is marked. `comparison_summary.csv` adds each mean's
standard error, the frames discarded and what the mean is over. The overlays
are drawn against each run's own clock where every run recorded one, so runs
saved at different intervals line up; they were drawn against the frame.

**Replicas are compared as replicas.** A seed is no longer taken as a sweep
axis to plot a trend against, and a study whose runs differ only by seed gets
a section setting the spread of their means against the error each run
estimated for itself, with the verdict `members.json` has always held and the
report never showed.

### A first page load is answered whole

**The GUI no longer answers a first page load with a server error on whichever
route lost a race.** The routes import what they need when first asked, a page
asks for many things at once, each in a thread of its own, and the package's
imports go round in a circle (`fastmdxplora.analysis` imports every analysis,
each of which imports `analysis.plotting`); two threads importing into it
together were refused by Python's import locks with "deadlock detected". The
Agent's plan was found without its size and time that way. The server now
imports those modules before it serves anything.

### The builder draws the system in its box

**Beside the numbers, the builder now draws what setup will build**: the chains
it keeps, copies from the assembly's symmetry included and coloured as chains,
and the ligands, inside the periodic cell it will build, to scale and turned
off its axes so it reads as a solid. The cell is the shape the name means, a
cube, a rhombic dodecahedron or a truncated octahedron, worked out from the box
vectors OpenMM lays out (the points nearer the origin than any periodic
image), so how much water surrounds the protein is seen rather than read. It is
said again as the settings change, with the numbers.

### The Agent is told when a mean is not a measurement

**What the Agent reads of a study's analyses now says when an analysis
withheld its mean, and why**, and when it gave a mean it said is not a
measurement. A series too short to measure records no mean, and the Agent was
told nothing of it: asked whether the RMSD had settled it had neither a number
nor a reason.

### The GUI follows the system's light or dark until a scheme is chosen

**Until a colour scheme is chosen in Settings, the GUI follows the system's,
as it changes.** The scheme the system asked for on a first visit was stored
as though chosen, so a system that went dark at sunset left the page light for
good. Only a scheme chosen on the page is kept now.

### The viewer's transport sits under its canvas

**The trajectory's play, step and scrub controls now sit directly under the
viewer's canvas**, above the display options, where they had been the last of
five rows. A long path in the builder's note on where results are saved now
wraps instead of pushing a phone's page sideways.

### An Agent's reply restored before the builder is ready still works

**A restored Agent reply's actions and its plan's size and time no longer do
nothing on a slow page load.** The reply hands its config to the builder, and
the builder draws from its list of settings; where the config arrived before
that list, drawing it threw, so *Download config*, *Copy the command*, *Run
here* and the plan's last two lines silently did nothing. A config that
arrives first now waits for the list.

### A mean is recorded with its unit, and the Agent is told it

**Each analysis now writes its mean's unit beside it** (`unit` in
`findings.mean`, read from its own axis: nm for an RMSD, nm² for an area per
lipid, empty for a count or a fraction), and the captions, the table of a
study's runs and the Agent read it from there. The Agent was handed each mean
as a bare number, so a model asked for the RMSD had nothing to say whether
0.013 was nm or Angstrom, and a mean whose error was withheld reached it as
"± nan". The captions and the run table knew the unit only for five analyses
named in the GUI; an end-to-end distance or an area per lipid had none.
Studies analysed before this keep the units known for those five.

### An Agent's answer shows what the study recorded, and opens its figures

**Under an Agent's answer about a study, each analysis the answer names is
listed with the mean the study recorded for it**, with its error and unit, or
marked where the analysis said its mean is not a measurement; choosing one
opens the Analysis page on that analysis's figure. The value is the record's,
whatever the answer said, so a number in the prose can be checked where it is
read; before, checking one meant finding the figure and reading its caption.
The analyses are found by what the answer says, and the Agent is asked to name
the analysis behind each number it quotes.

### A withheld mean says how much longer the run must be, and what that takes

**An analysis that withholds its mean for want of sampling now records how
much longer the run must be** (`shortfall` beside the mean: further frames,
and nanoseconds where the run's clock is known), and the report's convergence
section, under **What would support it**, gives the figure for the study: the
largest ask, rounded up, what it would take at the speed the study ran (from
its `cost.json`), and the config that extends the study in place. The Agent is
given the same, with that config where the study can be continued. Each mean
ended "the remedy is a longer run" and nothing said how much longer.

`sampling_shortfall` asked for nothing where a run could not resolve its own
correlation time: the ten samples such a run appears to hold are an upper
bound, which is why its mean is withheld, and the shortfall counted them as
met. It now asks for at least as long again and says the figure is a floor
(`lower_bound`).

### A run is held to checks its plan states, and ticked against them after

**An Agent's plan now states the checks the run will be held to** (each
measure equilibrated, its correlation time measurable, at least ten
independent samples per mean, the temperature within 5 K of its target, the
potential energy's range per ns per atom), **and the report's convergence
section ticks each after the run**: passed, failed, or not judged and why. The
Agent is given the same ticks, so "did it pass?" is answered against what was
promised. The checks are one list, with the thresholds the report's findings
already used, so a check and a finding cannot disagree.

### The runs of a study are compared on one page

**The Analysis page of a study of several runs now shows the runs side by
side:** one table with the settings that differ between them and the mean
each run recorded, with its error (or marked where the analysis said it is not
a measurement); a difference from the first run is marked only where it is
more than twice the two runs' combined standard error, the rule the written
comparison uses for a trend, and replicas, which differ only by seed, are set
against the errors they estimated for themselves instead. Under it, one
measure's series from every finished run, overlaid, in a palette told apart
by the colour-blind. The page had been empty for such a study: each run's
figures were inside the run, and the comparison was a document written once
the last run finished. `GET /api/runs-compared` gives the table, and
`/api/series` takes `run=ID` for one run's series.

### The viewer has one transport and one toolbar of named icons

**The viewer's thirty text buttons in five rows are now a transport and a
toolbar of icons.** The transport under the canvas steps, plays, goes to
either end and plays backwards, its play button showing what pressing it does;
the view's icons reset it, zoom, spin (one button now, where Spin and Stop were
two), fill the screen and save a picture; how the molecule is drawn and
coloured are two lists. Every icon is named to a screen reader and in its
tooltip, with its key where it has one, and shows where the keyboard is. A row
that repeated three of the transport's buttons is gone. The pocket cutoff,
the one place the viewer's angstroms meet the analyses' nanometres, is said in
both.

### The file picker says a path it cannot open as text

**The file picker put the server's refusal into the page as markup**, and the
refusal names the path it was asked for, which can come from a config written
by somebody else: a field holding `nowhere<img src=x onerror=...>` ran the
script when its picker opened. It is shown as text now, as is the builder's
reason for offering no analyses. Found by driving the picker and the Agent's
send path in a browser, which no test had done: a question typed and sent, a
file attached through the picker, the answer with what the study recorded,
and the thread kept with the study.

### The GUI is drawn from one set of tokens

**Every size on the page is now one of eight on a scale, every tint is mixed
from the scheme's own accent, and one rule rings whatever the keyboard is
on.** There were eighteen font sizes, the smallest (10px) on the uppercase
labels and file actions, where reading was hardest; those actions are now
sentence case at the size of every other control. Ninety-seven hover,
selection and active tints were written as the dark scheme's colours, so on
Paper, whose accent is blue, they were all still cyan. A notice appeared on a
fixed near-black carrying the scheme's text, which on Paper is near-black too;
and three buttons' sizes never applied, their `font` shorthands made invalid
by an `inherit` inside them. The contrast check in every scheme now reads the
mixed colours it had been skipping.

### Clusters are drawn in the figures' own palette

**The cluster figures now take their colours from the plotting module, as
every other analysis figure does:** Okabe and Ito's palette in colour, and
greys with a shape for each cluster when greyscale is asked for. They had
Tableau's ten colours written in, and came out in colour in a greyscale
report.

### A clicked atom is given as a selection

**Clicking an atom in the viewer now gives, on the Selection tab, the
selection for its residue and for the atom** (`chainid 0 and resSeq 189`,
`... and name CA`), each checked against the topology the analyses read and
with a button to copy it. The tab gave the residue, chain and atom's names and
left the selection to be written by hand, in a language where `resid 189` and
`resSeq 189` name different residues in most deposited structures. A residue
the analyses do not read (water, unless it is saved with the trajectory) is
said to be missing from it. `GET /api/selection` answers the same.

### `fastmdx diff`: what two studies were asked to do differently

**`fastmdx diff FIRST SECOND` lists the settings two studies, or two Configs,
differ in** (`--json` for a program). A study is read from its
`resolved_config.yml`; a phase setting either side leaves out is taken at its
default, so a short Config and the full one it resolves to compare as the same
study; and a path inside a study's own folder is said from it, so two studies'
trajectories do not differ for being in two folders. It exits 1 where they
differ, so it can gate a script.

### A residue can be given the protonation state asked for

**`setup.residue_states` gives named residues the protonation state asked
for, in place of setup's own choice:** `{A:57: HIP}` charges trypsin's
catalytic histidine; histidine takes HID, HIE or HIP, aspartate ASH or ASP,
glutamate GLH or GLU, lysine LYN or LYS. Setup chose every state from the
residue's usual pKa at the pH, and a histidine's tautomer from its hydrogen
bonds, with no way to say otherwise, which for a catalytic or metal-binding
histidine is wrong as often as not. A residue the structure does not hold, or
a state it cannot take, stops setup with a named refusal; what was set is in
the setup record's notes and in an Agent's plan.

### An extended study counts its first piece whole

**A study extended more than once no longer loses production from its count.**
A checkpoint from before the step counter was understood could carry a
whole-run step, and a step past the plan's production was read as one and had
the equilibration taken off it. Once a study had been extended, the plan it was
read against was the one the join had written over the study's own, with the
last piece's length: a first piece of 300 production steps, extended by 50, was
counted as 100, and the study's production went down as it grew, so an
extension to a total asked for too much. Only a sidecar that does not record
its trajectory's interval, which every checkpoint since has, is converted now.

### A study can run until what it is for is known

**`simulation.stop_when` runs a study until the measures it names are known as
well as asked, or a ceiling is reached, rather than for a length fixed before
anything was known:** `{measures: [{analysis: rmsd, standard_error: 0.01},
{analysis: sasa, relative_error: 0.05}], max_duration_ns: 50}`. `duration_ns`
is the first piece; after each, the analyses are read, and every run is
extended by what the numbers ask for (a withheld mean its own shortfall; a mean
with an error enough frames for the error to fall to what was asked, bounded
per round), joined and analysed again.

**By default the runs must be replicas, and must agree.** A run trapped in one
state settles and shrinks its error bar all the same; only runs started
independently can show it. So the rule asks for one system swept over
`random_seed`, is met only when the replicas' means agree within their own
errors, and judges the larger of the error they claim together and the error
their spread shows. `independent_starts: not_required` accepts one run's own
precision, and the record says what that leaves unchecked. A study that cannot
keep the rule (no replicas, a ceiling below the first piece, a method that
cannot be run in pieces, an umbrella study, a measure no analysis in it
computes) is refused before anything runs, in the plan as in the run.

Each round is recorded in `stopping.json`; the report, or for replicas the
comparison report, says how long the study ran and why, round by round; the
Agent is given the record; the plan says when the study stops; and a budget
prices it at its ceiling. In a parallel study the runs are extended side by
side.

### The Agent says what "done" means before the run

**Asked for a quantity to a precision, or to run until something is known,
the Agent writes the study's stopping rule** (`simulation.stop_when`): the
measures, the error each must reach, replicas over the seed and a ceiling,
shown on the plan's "Stops when" line before anything runs and judged by the
code after it. It is told which analyses record a mean a rule can judge,
and to present a precision it chose as its own choice, not the person's.

**A stopping rule the study cannot keep is now refused when the config is
validated**, not only when the study starts: `fastmdx check-config`, the
GUI's check and the Agent's repair loop see it, and the Agent repairs a rule
without replicas by adding them. A measure whose analysis records no single
mean (`rmsf`, `cluster`) is refused with the list of those that do; before,
it ran to its ceiling judging nothing. A mean that is never recorded during
a run stops the rule at once, since more production cannot supply it. One
system given to `FastMDXplora()` without a config is refused a rule when it
is constructed, before anything is created.

### A study running until it knows shows whether the answer is settling

**The Overview of a study with `simulation.stop_when` has a card, "Running
until it is known", that answers the question the rule asks.** For each
measure: the standard error after each round against the error asked for,
with the production at which it would reach it if it keeps falling as one
over the root of the frames (the estimate the next piece is sized by); the
mean after each round with every replica's own mean and error beside it, so
replicas that disagree are seen as well as said; the piece now running and
its time at the speed the study has run; and every round with what was
decided. It is read from the study's record (`GET /api/stopping`), so the
page and the report agree, and it asks again only while the study runs.

The record is now written before the first piece runs, so a study says what
it is running until from its start; a resumed study keeps the rounds it had;
and the record says how many runs were extended at once, which is what a
round's time rests on.

### The page is told when the study changes

**The GUI now hears of a change as it happens, instead of asking for
everything every three seconds.** It asked for seven answers a poll from each
open tab whether or not anything had changed, and was still up to three
seconds behind the run. `GET /api/stream` is a server-sent event stream: the
server looks at the study's files (their times and sizes, three folders deep,
twice a second) and the run's state, and sends one event when any of them is
different; the page then asks for what it draws, once. What the run writes
appears within about a second, and an idle page asks for nothing. The poll
stays as a fall-back, every thirty seconds while the stream is open and at
the refresh setting where it cannot be. Only that something changed is sent,
never what, so every answer still comes through its own route and checks; a
stream ends when the server shuts down, so stopping the GUI is not held by an
open tab.

### The builder asks what a study is for

**`simulation.stop_when` is a form in the builder, not YAML in a box.** It was
drawn as a mapping box whose placeholder read "measures: [object Object]".
Now each measure is chosen from the analyses that record one mean, with the
error it must reach in its own unit (named: "to ± nm") or as a percentage of
its mean; then the most production any run may reach, and whether replicas
must agree. Where they must and the study has none, one button sweeps the
seed over three values; unticked, the form says what one run's precision
leaves unchecked. A row being written is kept until it is whole, and only
whole rows reach the config.

The unit each analysis records is now known by name for all of those that
record a mean (end-to-end and pair distances, ligand RMSD, area per lipid,
bilayer thickness, moments of inertia, coordination number), as their own
axes state it, for the form and for studies analysed before units were
recorded.

### Equilibrated, converged or determined, never "settled"

**What the software says now uses the physics' own words.** "Settled" is not
a physics term, and it was standing for three that are: an observable
*equilibrates* (the structure, the solvent, a bilayer's area, a window at
its restraint), a bias or a surface *converges*, and a mean or a protonation
state is *determined*. The statistics had dropped the word already; it
lingered in the Agent's instructions, two refusals (a run whose segment means
drift "had not equilibrated at the scale of the whole run"), the log, the
builder, the Overview, the documentation, and two cases of the guardrail
corpus, now "a run that never equilibrated" and "a run that equilibrated,
transient included". A study with a stopping rule runs until each measure is
*determined* to the precision asked ("Determined as asked", "Running until
it is determined"), and a run trapped in one state is said to look
equilibrated there, which is the trap. The `Settled` alias and the `settled`
key in older records are still read.

### A preparation can be repeated

**Preparing one structure twice now gives one system, not two.** OpenMM's
Modeller places the hydrogens it adds at random before minimising them, and
picks at random which waters become ions, both from Python's `random`, which
setup never seeded; the hydrogens set the solute's extent, and the box and
its water follow. Six preparations of a decapeptide came out at 4,265 to
4,556 atoms in boxes 2.855 to 2.916 nm wide. `setup.random_seed` now seeds
those choices; where it is not given a seed is drawn, recorded in
`setup_parameters.json` and written into `resolved_config.yml`, so every
preparation can be repeated from the study it produced. Setup's minimisations
run on one CPU thread (several threads add forces in whatever order they
finish, which moved a hydrogen by 0.03 Angstrom and, once in four, the water
by nine atoms), the velocities written to `state.xml` are drawn from the same
seed, and Python's own random state is put back afterwards. The same seed
now gives the same atoms at the same positions; a bilayer, which OpenMM packs
with dynamics of its own random stream, is the exception and is said to be.

The methods paragraph states the seed. A sweep over `setup.random_seed`
counts as replicas, and runs that share a setup seed are no longer warned
that they will be prepared differently. The claim that "solvation does not
place water the same way twice" is corrected wherever it was made: it was the
unseeded hydrogens and ions. A test of setup's size estimate that measured
this spread as much as the estimate (it failed once, 4,406 against 4,619)
now prepares from a fixed seed.

### A study that stops says what would fix it, and what the fix costs

**When a study or `fastmdx resume` stops, the console prints what would fix
each thing that stopped it, the command that runs the fix, and how long that
takes at the speed the study itself ran.** A stopped run, and runs a stop
kept from starting, are one `fastmdx resume` priced at what remains of each.
Umbrella windows that recorded too few values are run again with
`--rerun-window` at the length that gives the thinnest the values it needs;
windows that ran with settings the config no longer gives are named to run
again; a window that failed is run again with every window it kept from
starting, which `--rerun-window` otherwise refuses; gaps between windows get
the design the windows measured, as a config. Any other refusal is answered
within what the registry lets it say: a setting's values where the schema
holds them all, the setting alone where the value is a judgement, the install
command where there is one, and, where only the person can decide (a
ligand's protonation), where that choice is recorded and never what it
should be.

The price is production and equilibration in nanoseconds and the wall time
at the study's own recorded speed, or another run's of the same study; with
no speed measured, no time is given. The Agent's run status carries the
same, and it answers "why did it stop, and what now?" from it;
`fastmdx resume --json` carries it as `remedies`; `fastmdxplora.remedies`
gives it to a program.

### A residue's protonation state is chosen from the structure in the builder

**`setup.residue_states` has a control of its own in the builder,** in place
of a box for YAML that needed the chain, the number and the state's name
known beforehand. The preview of what setup will build now lists every
residue of the structure that can take another state (histidine, aspartate,
glutamate, lysine) with the states each takes, and the builder offers them by
kind, each state with what it is ("HIE, neutral, hydrogen on NE2"). Where a
structural metal is within 3 Å of a residue's side chain, the atom and the
distance are said beside it ("NE2 is 2.1 Å from ZN A:301"), a fact about the
structure; the state is left to the person. Each histidine is marked in the
picture of the system and a click on one adds it and asks for its state;
residues given one are marked with it. A row reaches the config once its
state is chosen.

### A refused setting is said on its own field in the builder

**When the builder's config is refused, the refusal is said on the field of
the setting it is about, with what would fix it.** It was one line under the
buttons, with the setting folded away in a closed section further up the
page. The refusal now reaches the page with the setting it names and its fix
(`fastmdxplora.remedies`), from showing, downloading or copying the config
and from **Run**; the section is opened, the field outlined and focused, and
the fix is said within what the refusal may say. Where the schema holds a
spelling near what was given ("did you mean 'dodecahedron'?"), a button
offers it and nothing changes until it is pressed; changing the field takes
the refusal away. A number outside what a quantity can be now records the
block it was in, so its field can be found.

### The report says a seeded preparation repeats

**The report's Reproducibility section still said that solvation could not be
seeded and that running the configuration again gave a different atom count,
after 1130 made the preparation repeat.** It now reads the study's records:
where setup recorded its random seed, a rerun of `resolved_config.yml` is said
to prepare the same system, with the seed and whether it was drawn, and a
bilayer, which OpenMM packs with a random stream of its own, is named as the
exception; a study prepared before the seed was recorded is still said to give
a slightly different atom count. The dynamics are said separately: where
`simulation.random_seed` was given a rerun starts from the same velocities,
and whether it repeats step for step depends on the platform, since OpenMM's
GPU platforms can differ in the last bit of a force unless asked for
deterministic forces; where none was given, a rerun is a new trajectory of
the same system.

### Each figure says what made it, and the command that makes it again

**A chip at the foot of each figure on the Analysis page names the release
that drew it, and opens what made it:** the packages whose versions decide
its numbers, when it was made, the trajectory and how many frames it rests
on (and every how many), the selection and the options, and the command that
draws it again. All of it was recorded (the analysis manifest, the
analysis's `options.json`, the Manifest's record of who produced the phase)
and none of it was shown, so a figure copied into a paper left its study
behind. The command reruns the one analysis over the same frames, with the
same selection and options written out rather than left to defaults, into a
folder of its own beside the study; it is the command line's own rendering,
and a test runs it and gets the same numbers byte for byte. Where a setting
has no flag, the config is given instead; a figure made by another release
says so.

### A figure is drawn at the width a journal prints it

**`analysis.figure_width` draws every figure at a journal's column width,
with its type sized for it:** `single_column` (89 mm, 7 to 8 pt type, lines
and ticks thinned to match) or `double_column` (183 mm), beside `page`, the
6.5 in the figures have always been drawn at. A page-width figure scaled into
one column took its 9 pt ticks to about 5 pt, below what most journals accept.
The figure is drawn by the analysis itself at that size, so nothing is
rescaled after the fact, and an analysis's own proportions are kept. The
width is recorded in the analysis manifest, and the chip on each figure (1135)
gives the command that draws it again at one column or two; a test draws the
RMSD at one column from that command and gets a figure 88 mm wide over the
same numbers.

### The Agent looks with the software's own tools before it answers

**The Agent may look before it replies**, up to four times: a reply that
opens `USE: <tool>` runs the tool and the model is asked again with what the
software said. `inspect_structure` gives a structure's chains, protein
residues, ligands, ions and water, the residues whose protonation state a
study may set and any side chain by a structural metal; `preview_setup` what
setup will build from a Config and how long the study takes here;
`check_config` whether the validator accepts a Config, and if not what would
fix it, and if so the plan; `check_selection` what an MDTraj selection
matches; `read_study` another study's record (its Config, findings, checks,
rounds and fixes), so "compare this with last week's run" is answered from
both records. It wrote sizes, times and chain names from what it was given, which
for anything the software measures meant guessing. It is told to look rather
than guess and to quote the software rather than contradict it. The tools
only look, a look is not an attempt, and hosted they read inside the
workspace only; a tool reads a structure or a study's record and nothing
else. What it looked at
is folded under its reply as **Checked with the software** and kept with the
thread, and `fastmdx agent` prints a line for each (`fastmdxplora.agent.tools`).

### A fix the software runs is run from the Overview or by the Agent, when asked

**A study that stopped has a "What would fix it" card on the Overview**: each
thing that stopped it, its fix, the command and what it costs at the study's
own speed (1131). A fix that is this software's own command, `fastmdx resume`
or windows run again with `--rerun-window`, has a **Run it** button, which
asks once more with the price in view before anything starts, and the run is
followed on the Overview. Told to carry the fix out (*resume it*, *rerun those
windows*), the Agent replies `DO: run the fix`: the first such fix is shown
with its command and price, and runs when the person says yes. The command's
arguments are the ones the remedy built from the study's record, never text
from a request or a reply; a fix waiting on a choice only the person can
make, a setting to change and an install command are said and never run.
`GET /api/fixes` and `POST /api/fix` are answered on loopback only.

### The figure tests leave the logger as they found it

**A test module's fixture that ran the command line left the package logger
unable to propagate for every test after it** (1135's figure tests), so a
later `caplog` assertion read nothing: the suite's own restoring fixture takes
its baseline after module fixtures are set up, and took the command line's.
The fixture now puts the logger back itself, and a test says so. Found by the
full suite, where a test of the command line's logging failed after it.

### The GUI imports the modules this round's routes use before it serves

**A test of a first page load, seven requests at once, answered 500 to one
of them once in a full run under load** and passed in 24 bursts of eight
fresh servers since. The modules 1131-1138 added to what the routes import
on first use (`fastmdxplora.remedies`, the figure chip's, the fixes' and the
Agent's tools, and the command line's parser the chip consults) are now
imported ahead with the others, as 1104 did for the analyses, since two
first requests importing them together can meet in the package's circular
imports. The test now names the route that answered 500 and what it said,
so a recurrence says where to look.

### A refused Run here in the Agent says what would fix it

**A Config the Agent's *Run here* refused came back as the refusal alone**,
while the same refusal in the builder carried its fix (1133). Every coded
refusal of *Run here* now carries its remedy, shown under the button: the
setting to change, or the install command where OpenMM or another package is
missing (that refusal is now coded `environment.backend.missing`). Where the
fix is a setting of the study, **Ask the Agent to fix it** sends the refusal
into the thread as the person's next message and the Agent rewrites the
Config; a budget, an install and a choice only the person can make are said
and not handed to the model. An `autonomous` Config that carries its own
`budget_hours` was refused for the Settings field being empty; it now runs
with the Config's ceiling, the field taking precedence where both are given.

### A window runs again at a force constant the person names

**Holding one umbrella window harder meant writing `force_constant` as a list
by hand**, every other window at the constant it ran with, before
`--rerun-window` would run it again. `--rerun-force-constant K` does it: the
windows `--rerun-window` names are held at K and every other window keeps its
own, and the study's `resolved_config.yml` records the list, so the next
recombination and the next window run again from it read the springs the
windows ran with. The first Config, which still gives the window its old
spring, is refused by name rather than recombined with the wrong one.
`windows_held_at` in `fastmdxplora.simulation.umbrella` gives the same Config
from Python.

### Windows run again from the GUI at the values the person names

**Told "rerun window 3 at 6000" or "windows 2 and 5 again for 4 ns", the
Agent replies `DO: rerun windows 3 at 6000`**, and the software does the rest:
it reads the windows and the numbers from that one line by a strict pattern,
checks them against the study (its own windows, positive numbers), builds the
command from the study's record (`--rerun-window` with `--rerun-force-constant`
or `--simulate-duration-ns`), and asks the person with the spring in its unit
and the price at the study's own speed. `POST /api/fix` takes the windows and
values as well as a fix's number, on loopback only; the Agent uses only the
values the person gave, and asks for one it was not given. A window run with
settings the config no longer gives is now said in its variable's units
(rad and kJ/mol/rad^2 for a torsion, where it said nm).

**A fix was priced with equilibration and production the runner does not
run.** The price read a run's lengths with defaults of its own: a run naming
no length was priced at no production (the runner runs 2 ns), and
equilibration at 1.5 ns whatever the timestep (the runner's is a number of
steps: 3 ns at 4 fs). It now reads them through the runner's `plan_stages`.

### Looking at a structure says when setup builds more chains than the file

**The Agent's `inspect_structure` gave the file's chains and residue count
beside the assembly's titratable residues without saying which was which**:
for 1HHO, chains A and B and 287 protein residues beside 38 histidines, twice
the file's, since setup builds the tetramer the file declares. It now says
that setup builds the biological assembly, names its chains, and says the
residues listed are the assembly's. Found writing the questions that measure
the Agent's looking.

### Whether the Agent's looking helps is measured, not assumed

**`python -m fastmdxplora.validation.agent_looks`** asks the configured model
six questions the software answers itself (a solvated system's size, a box's
width, a structure's residues and ligands, the atoms a selection matches, the
histidines of the assembly setup builds), with the tools and without, and
counts the replies that agree with the software and how many looked with the
tool each question calls for. The questions, the tolerances and how a reply is
judged are fixed in `preregistration/agent-looks.md` before any reply was
seen. Every reply is kept in the output file.

### The Report page's figures say what made them

**The chip 1135 put on each Analysis figure is now under each of the same
figures on the Report page**: the release, the packages, the frames, the
selection and options, and the command that draws it again, with the two
column widths. One chip and one panel, from the same record
(`figure_provenance`, now also in the report's payload).

### The viewer measures a distance, an angle and a dihedral

**The viewer said where a clicked atom was and nothing about how far it was
from another.** With **Measure** on (the ruler in the view tools, or M), two
atoms clicked give their distance, three the angle at the middle one and four
the dihedral about the middle bond (MDTraj's sign), drawn in the structure
and listed in the Selection tab in angstroms and nanometres or degrees. They
are measured in the frame on screen, as drawn, and follow the trajectory as
it plays; Escape clears them. Two atoms can be measured over every frame:
**Over every frame** gives the command that runs `pair_distance` over the
study's trajectory, with the minimum image, into a folder of its own, from
the atoms' selections, each checked to name one atom
(`GET /api/measure-over-frames`). Run, it writes MDTraj's distance at every
frame.

### A plan says a membrane's box and a ligand named by its residue

**The plan said a membrane study would be built in a dodecahedron**, the
`box_shape` default, which setup does not use for a membrane: its box is
rectangular, built from whole patches of bilayer. It now says so. **A ligand
named only by its residue in the structure** (`setup.ligand_name`, with no
file) was not in the plan at all; it is now said, and a file and a residue
name together are said together. Found writing the builder's starting
points.

### An umbrella study opened in the builder keeps its umbrella

**A Config handed to the builder as a mapping** (the Agent's reply, through
its Download config, Copy the command and Open in the builder) **was checked
in place**, and the validator expands an umbrella block into a run per window
in place, so the form was filled from the first window. The umbrella was gone:
what was downloaded, copied or run from the builder was one plain run of the
structure. It is checked on a copy now, as a Config read from a file always
was, and what the builder writes runs every window with its centre and force
constant. The Agent's own Run here was not affected: it runs the Config it
wrote. Found writing the builder's starting points.

### The builder offers studies to start from

**A first study began at an empty form.** The Config page now opens with
**Start from an example**: a protein in water, a protein and its ligand, a
membrane protein, a study run until a quantity is determined, and a free
energy along a distance. Each is a complete Config the validator accepts,
following a recipe on the examples page and naming a real structure so it
runs as it stands; each tile says what it is for and, from its plan, what it
will run. Chosen, it is loaded into the form as any Config is, and the note
says what to change first. Folded, the gallery stays folded
(`gui/starters.py`, in the schema payload).

### Every study in the workspace, and two compared

**The GUI showed one study at a time**, and another was opened by walking to
its folder in the picker. **All studies**, at the top of the sidebar, finds
the studies under the workspace, or a folder chosen, and says each in a card:
its structure, the kind of study (one run, replicas, a sweep, umbrella
windows, a trajectory analysed), where it stands (completed, running,
stopped, failed), when it began, the means it recorded with their errors,
whether an umbrella study's free energy was recombined or refused, and a
figure it drew. Search narrows the cards as typed; **Open** makes one the
study on screen. Two chosen are **compared**: the settings in which they
differ, defaults filled in, as `fastmdx diff` says them, and the means both
recorded, a difference marked resolved only past twice their combined
standard error, as the Analysis page marks runs of one study. Everything is
read from the studies' records (`gui/workspace.py`); the routes are loopback
only, as browsing folders is, and inside the workspace when hosted. The page
scripts are now told when a page opens (`navigate`), which the Report page
already listened for and was never sent.

### A browser test waits for a chart as long as the others

`test_the_charts_redraw_in_the_new_scheme` waited 30 s for the temperature
chart's first value, the only browser test left at that; beside a full suite
on two cores it took longer once. It waits 60 s, as the rest do.

### The Agent's reply is shown as it is written, and can be stopped

**A reply came back whole**: the thread said "Thinking" for as long as the
model took, a config or a long answer included, and nothing stopped it but
closing the page. The model is now asked for a stream (content-block events or
the OpenAI chat shape, so a local or compatible server streams too), and the page
is sent each piece as it arrives, each look the Agent takes as it takes it,
and at the end the same answer as before (`POST /api/agent/propose-stream`,
one JSON event a line). While a reply is written the send button stops it:
the request to the model is closed with it and nothing it had written is
kept. A browser without streams asks for the reply whole.

### A residue clicked in the viewer offers its states for a new study

**The builder's preview offered each residue's protonation states before a
run (1132); after one, the viewer did not.** A histidine, aspartate,
glutamate or lysine clicked in the viewer now offers its states in the
Selection tab, each with what it is, and says what this study set it to or
that setup chose. Choosing one opens the Config page with this study's
Config and that residue in `setup.residue_states`: the residue is named as
setup builds the structure (its chain and number there, whatever the force
field renamed it in the trajectory), and what tied the Config to this study
(its output, the prepared system it reused, the segment it carried on, who
wrote it) is left out. Nothing runs until the person runs it
(`GET /api/residue-states`).

### A model of an ensemble is prepared by name, and the models are starts

**An NMR entry deposits its molecule as an ensemble; setup prepared the first
model and said nothing of the rest.** `setup.model` names the model to
prepare, as the file numbers them, and a model the file does not hold is
refused with the numbers it does. Unset on a file of several, setup's record
and the builder say how many there are. Swept, the models are replicas that
start from different structures: the plan says so ("3, from models 1, 8, 15
of the ensemble"), a stopping rule counts them as the independent starts it
asks for (replicas over a seed share one structure and test trapping only as
far as their dynamics carry them apart), and the comparison, the Analysis
page and the Studies page treat them as replicas. The builder's estimate reads
the model named (`fastmdxplora.setup.ensemble`).

### Two browser tests wait for what they read, as CI showed they must

CI on `1bd10e9` failed two browser tests on timing alone. The contrast test
read the Overview while the loading screen was fading out, so its text was
half transparent over the page and read as unreadable; it now waits until the
loading screen is gone. The citation test gave a smooth scroll 15 s where the
other browser tests allow 60; it allows 60.

### What a trajectory gives is analysed, computed or determined

A simulation is not an experiment, and what the software said of its results
now uses the words of the field. A mean the analysis withholds is "not
determined" (it was "not a measurement") in the report, the Analysis page,
the comparison of runs, the Studies page and the Agent's answers. A stopping
rule's entries are quantities, the builder's section of analyses is
"Analyses", and the convergence checks read "each observable equilibrates
before it is averaged" and "each observable's correlation time is resolved by
the run". Refusals, warnings and the docs say computed, analysed, sampled,
defined or resolved where each is meant. "Measured" stays where it is the
right word: a machine's speed, an experimental order parameter or structure,
the viewer's ruler, and record keys such as `not_a_measurement` and
`stop_when.measures`, which keep their names so existing studies still read.

### The GUI imports everything its routes reach before it serves

CI on macOS with Python 3.13 answered 500 to `/api/schema` in a first page
load of seven requests at once. The schema route imports the builder's
schema, and through it `setup.pdbfix`, `simulation.stopping` and the
analysis descriptions, only when first asked, while the builder's preview
imports into the same `setup` package: two threads importing into the
package's circular imports together is refused by Python as a deadlock. The
server imported a hand-kept list of modules ahead to prevent exactly this
(1104), and the list lacked the schema route's. The list is now read from
the source (`gui/route_imports.py`): every module of the package the server
imports, at the top of a file or inside a function, followed to the end, 178
of them, found as files and read as text so that finding them imports
nothing. The GUI starts in the same time as before. A failing route now logs
its traceback at debug level, and the concurrent first-load test shows it.

### The starters test reloads once the fold is kept

The builder keeps the starters card's fold when the card's toggle event
fires, a moment after the click. The test clicked and reloaded at once, and
under load the reload came first. It now reloads once the fold is kept.

### A module is found by its name as Python spells it

CI on macOS failed on `e0e5829`, every Python: the GUI's list of modules to
import before serving (1158) held `fastmdxplora.agent.Queue`, which is a
class that `from fastmdxplora.agent import Queue` names. macOS's file system
ignores case, so looking for `agent/Queue.py` found `agent/queue.py`, while
Python's import, which does not ignore case, refused the name. Module files
are now matched by exact name, folder by folder. A test makes the file system
ignore case as macOS's does, on any platform.

### The default stage lengths are times: 500 ps, 1 ns and 2 ns

The defaults were step counts, 250,000 steps of NVT, 500,000 of NPT and
1,000,000 of production. At the default 2 fs timestep those are the 500 ps,
1 ns and 2 ns every text said; at 4 fs, which hydrogen mass repartitioning
allows, they ran 1 ns, 2 ns and 4 ns, while the plan, the methods paragraph
and the Agent said 500 ps and 1 ns. They are times now (decided 2026-09-30),
kept once in `simulation/lengths.py`, and the steps follow the run's
timestep. The runner, the cost estimate and the ensemble a config implies
each kept their own copy of the step counts, and the continuation of a
stopped study already counted times, so at 4 fs it and the runner disagreed;
all four read the one set now. A study at 4 fs that states no lengths
equilibrates for half the steps it did, and produces for half; a study that
states its lengths, in steps or in time, runs as it did.

### A ligand in a structure given by identifier needs no file

Asked for benzene in T4 lysozyme L99A (181L), the Agent looked at the
structure, was told "BNZ, HED looks like a ligand and has no chemistry",
asked for a benzene file and whether to leave out HED. Setup needed
neither: for a structure given by PDB identifier, `heterogens: auto`
fetches each ligand's chemistry from the entry and discards
crystallisation additives (HED) and ions from the liquor by itself. The
advisory checked for an identifier in the path it was given, and every
caller gave it the file the identifier had been fetched into, so it said
the same in the builder. It is not said now of a structure given by
identifier, nor of a study's prepared system. The Agent's look at a
structure says what setup does with each heterogen, and for a ligand to be
simulated, that setup fetches its chemistry from the entry, or, for a
structure given as a file, that its chemistry must be given. The help for
`heterogens` and `ligand`, which the Agent reads, says where the chemistry
comes from, and the advisory is plural where the ligands are.

### A link in a reply ends where the address does

The Agent wrote "save https://files.rcsb.org/ligands/download/BNZ_ideal.sdf."
and the page linked the address with the sentence's full stop inside it,
which is not a file RCSB has. A full stop, comma, colon, semicolon or mark
at the end of an address is now left after the link, except the semicolon
of an escaped character, which is the address's.

### The first run of the Agent's looking, recorded

Run on 2026-09-30 with three repeats: 18 of 18 replies agreed with the
software with tools, all 18 having looked with the tool each question
calls for, and 18 of 18 without. By the pre-registered rule no question
separates the arms. The replies show why: these are well-known entries,
and their counts are within what the model knows; without tools it gave
the two sizes as ranges and said each count was from memory. The result
is added to `preregistration/agent-looks.md` below what was registered,
which is unchanged, with what a set that could separate the arms needs.

### A report stays shown through a failed fetch

CI on `e0e5829` (Ubuntu, Python 3.11) failed waiting for a figure's chip to
be visible on the Report page. The page asks for the report several times
as it opens (on loading, on being shown, when the study's state changes). A
fetch that failed after one had succeeded hid the document, and the next
success found the same text already rendered and returned, so the report,
its figures and their chips stayed hidden until the report changed. A
failed fetch now leaves a report already shown, and one that fails before
any has succeeded is tried again, up to five times, further apart each
time: a finished study's state does not change, so nothing else would ask.
A test fails the fetches in a browser, and fails on the old page.

### A figure is plotted, and a molecule rendered

What the software said of its figures and the viewer now uses the field's
words. A figure, a curve, a surface or a chart is plotted: the chip under a
figure says "Plotted for" its width and gives the command that plots it
again, an analysis with nothing to show says it has no surface, result or
pull to plot, and `figure_colours` and `figure_width` say how a figure is
plotted. The viewer's representation is chosen under "Representation", and
a structure in the builder or the viewer is rendered. A ligand's chemistry
file is said to give a form, not to draw it. "Drawn" stays where it is the
statistical word: a seed or velocities drawn at random, pairs drawn once. A
test holds pages, messages and the docs to it.

### The Report page's chip tests say what the page holds when they fail

Both tests of a figure's chip on the Report page failed on CI's Ubuntu 3.11
job, the only one that runs the browser tests, on `e0e5829` and on
`38505df`, and pass here with the same browser, the same order, coverage
and the newest Markdown. Waiting in vain, they now say what the page holds:
whether the report or its empty state is shown, the addresses of its
figures, whether the chip code is there, what `/api/report` returned, and
what the page logged.

### Ctrl+C says the GUI stopped, on a line of its own

Stopped with Ctrl+C, the GUI printed nothing. The terminal had echoed `^C`,
and without a newline after it the shell's next prompt began on the same
line, which zsh marks with a `%`. It now prints "GUI stopped." on a line of
its own, from `fastmdx gui` and from a GUI left open after `fastmdx
explore`. A test starts the GUI as its own process and stops it with one
interrupt.

### The Report page renders the report on any install

The two chip tests that failed on CI's browser job said why once 1167 let
them: the report route answered `rendered: 'plain'`. The `markdown` library
was in the `[pdf]` extra alone, so an install without it, CI's `.[test]` and
`.[md]` among them, showed the report in the GUI as plain Markdown, with no
figure in it and no chip under one. It is a dependency of the package now,
in `pyproject.toml` and in the conda recipe's base group, and `fastmdx info`
no longer lists it as an optional backend for the PDF. A test holds both
declarations to it.

### The stopping rule's stated precision, pre-registered

A study run until it is determined stops at the first look where its error
is within the target, and an error read low at that look is the one it
reports. `fastmdxplora.validation.stopping_calibration` asks whether that
stated precision holds: series with a known true mean are made round by
round, recorded as every analysis records a series, and judged and
extended by the rule's own loop, `run_until_known`, so nothing of the rule
is reimplemented. Seven cases, from fast and slow correlated series to two
slowly exchanging states, and the check under the rule that withholds a
mean whose run does not resolve its correlation time, counted on its own.
What is counted, the seeds and what is claimed are in
`preregistration/stopping-calibration.md`, written before any coverage
was computed. Two seams make this possible without a copy of anything: what
an analysis records of a series is one function, `statistics.mean_record`,
which every analysis now calls, and the loop can be told how much
production a run has done.

### The stopping rule's stated precision, as counted: it does not hold

The calibration pre-registered in 1170 was run on its registered set (seven
cases, 5000 studies, and 6000 series for the check under the rule), and no
claim holds. A single run that stops reports an error about half the size the
truth needs: the truth was within one reported error in 42.7% of studies of a
fast-decorrelating series and 31.0% of a slow one, against a floor of 62.4%,
and within two in 70.9% and 51.1%. Three replicas came closest (64.4% and
91.6%), but 20% of fast and 66% of slow replica studies reached their
ceiling, because the check that withholds a mean whose run does not resolve
its own correlation withheld 19% to 41% of stationary series 50 to 250 times
their inefficiency, while giving a mean for 11% of series 1.25 times it. A
transient shared by replicas from one start left them a mean biased by about
one error. Studies trapped in one of two states looked determined in 7.4%
(one start) and 4.6% (drawn starts) of cases, every one with the truth
outside two errors. The counts, the causes found afterwards (the start
discarded where the error reads smallest, the halving check's noise, the
sample mean's bias on the inefficiency, the few degrees of freedom of one
run's error, and the stop itself) are in
`preregistration/stopping-calibration.md`; every study is in
`preregistration/stopping-calibration-registered.json`. The documentation of
`stop_when`, and the report's *How long it ran, and why*, no longer say its
error is "biased a little low": they say how far, and to read it as a lower
bound.

### An error on a mean holds the truth about as often as it says

Chosen on the registered set of the stopping rule's calibration (1171), after
the counts there showed single-run errors about half the size the truth
needed. Every analysis's mean and error change with it:

- **The inefficiency is corrected for the sample mean.** An autocorrelation
  taken about the sample mean reads low by about `g/N` at every lag; summed
  over the lags kept, the inefficiency was a tenth low at 25 times its own
  length. The sum itself is now taken by Fourier transform, the same numbers
  in `n log n`.
- **After a discard, the error is the whole run's**, scaled to the frames
  kept, unless discarding gained at least twice the independent samples. The
  start is chosen where what remains reads least correlated, so an error from
  what remains read low: 60% within one error on stationary series, where the
  whole run's gave 66%.
- **The start discarded is the latest that keeps within a tenth of the most
  independent samples**, rather than the one that keeps the most, which leaves
  the most of a relaxation in the mean.
- **A correlated run resolves its correlation time at 25 independent
  samples** (`statistics.RESOLVED_SAMPLES`), replacing the check that halved
  the series, which withheld 19% to 41% of long stationary series at random
  and passed the means whose errors were too small. A withheld mean's
  shortfall asks for 25.
- **Each mean records its error's degrees of freedom** (`degrees_of_freedom`,
  the frames over the lags summed), and `stop_when` widens each error by
  Student's t at them, and judges a single run alone only once its mean rests
  on 50 independent samples (`stopping.JUDGED_ALONE`).

Counted on the registered set, single runs and replicas of stationary series
held the truth within one error in 65% to 70% of studies and within two in
91% to 97% (from 31% to 65% and 51% to 92%). A single fast run now stops at a
median of 25 ns rather than 6.6. Not remedied: a relaxation shared by replicas
from one structure still biases their mean by about 0.4 of its error, slow
replicas reached a 200 ns ceiling in 41% of studies, and studies trapped in
one of two states looked determined in about one in ten. The counts, what was
tried and not taken, and what the held-out set was to show are in
`preregistration/stopping-calibration.md`.

### The calibrated error holds on a held-out set

The remedy of 1172 was counted on the held-out set its registration named
(5000 studies and 6000 series with seeds it had not seen), with the claims it
had to meet written down and committed first. Every one held: the stated
precision for single fast and slow runs and for fast and slow replicas (65.4%
to 69.2% of studies within one error, 93.5% to 96.4% within two), and the rule
usable on fast replicas, slow single runs and the transient (93.4% to 99.0%
determined before the ceiling). As expected, a transient shared by replicas
from one start still biases them (60.3% and 87.3%), slow replicas still
reach a 200 ns ceiling in 44% of studies, and a study trapped in one of two
states looked determined in 9% to 13%. Every study is in
`preregistration/stopping-calibration-heldout.json`.

### A figure an answer cites stays in view

Opening a cited figure from an Agent's answer scrolled to its card, and the
figures and charts around it then took their height and moved it: the RMSD
card ended a whole card above the view here, and CI's browser test of it
timed out (Ubuntu 3.11, on `52877c1`), most likely for this reason. For a few seconds after it is
opened, while the page's content changes size, the card is brought back,
unless the reader scrolls, clicks or presses a key. The card is looked for
whenever results arrive, for up to a minute, where it was looked for six
seconds; the Analysis page records which figure it was opened on; and its
grid of figures is rendered again only when a figure changed (every poll
reloaded each one where a study has no sections). The browser test waits on
what the page keeps rather than on the mark that fades, and says what the page
held if it times out.

### Replicas average from the start they share

Replicas over a seed begin in one structure and share its relaxation, and
each run's own equilibration detection kept a little of it: on the stopping
rule's calibration, three such replicas left their pooled mean biased by
about half its error, the one case 1172 did not remedy (60.3% within one
error and 87.3% within two). Before replicas are judged, the start is now
found again on their frame-by-frame average (`statistics.shared_start`),
where the relaxation is the same and the noise smaller, and each run's mean is
taken from the later of its own start and that one, written into its record
with `start_shared_with_replicas` (`simulation.stopping.share_the_start`,
read from the series each analysis writes; a run without it is judged as
written). `summarise` and `mean_record` take `start_at_least`. On the
registered set the transient holds (65.1% and 93.0%), at a median of 44 ns per
replica rather than 32, and studies trapped in one of two states looked
determined less often (7.2% and 4.2%, from 10.8% and 8.6%). A single run is
unchanged. What a second held-out set has to show for it to be adopted is in
`preregistration/stopping-calibration.md`, committed before it was counted.

### The shared start holds on a second held-out set

The start replicas share (1175) was counted on a second held-out set
(indices it had not seen, with its claims committed first), and every claim
held: the stated precision for fast, slow and relaxing replicas (67.4% to
68.6% of studies within one error, 94.2% to 94.3% within two; the relaxing
case's mean `(value - truth) / error` +0.18) and the rule usable on fast and
relaxing replicas (97.9% and 98.6%). Slow replicas still reach a 200 ns
ceiling in half their studies, and studies trapped in one of two states
looked determined in 6.2% (one start) and 3.4% (drawn starts). The
documentation and the report's *How long it ran, and why* now say that a
state no run left is what the error does not include.

### Replicas run for a fixed length are compared from the start they share

The shared start of 1175 applied only to a study run until it is determined.
A campaign of replicas run for a fixed length (members differing only by a
seed or by an ensemble's model) set the spread of its members' means against
their errors, and pooled them, from each run's own start, which keeps a little
of the relaxation they share. `aggregate_members`, and so `members.json`, the
comparison report and the GUI's runs compared, now take each member's mean
from the start the replicas share, written into its record as the rule writes
it. A record already written from it is not written again, and a study that
cannot be written to is read as it stands. Members that are variants keep
their own starts.

### A campaign of replicas checks the error each run states

`python -m fastmdxplora.validation.replica_calibration <campaign>` sets the
spread of replicas' means against the mean error each run states, for every
analysis that wrote a series of its frames in every replica, three ways: as
recorded when the runs were analysed, computed again by this release from
each run's own start, and from the start the replicas share. It writes
nothing in the campaign, and refuses members that are variants rather than
replicas. It is the read-back for a set of replicas run before 1172 (V5r's
errors were five to ten times too small): the same trajectories, read by the
calibrated estimator, without simulating again.

### What the records say matches what the code does

**Help, docs and records that said something the code does not are
corrected.** The `chains` help and the configuration reference said the
default is every chain; setup takes the biological assembly the file declares,
and every chain only where it declares none. `MIN_PYTHON` said 3.9 while the
package requires 3.10. The resume figure quoted 8×10⁻⁸ nm where the code and
its test measure about 1×10⁻⁹ nm at the same thread count. The manifest now
records which model wrote an agent-written study (`agent.model`), which only
the resolved config kept. The config language shown to a model gives each
number's range and says what each section is for, and describes `execution`
when asked. Stale docstrings (checkpoint sealing, sequence input, the
metadynamics surface) now describe the code.

### A campaign says when runs will share a GPU

**More parallel workers than listed devices is now said.** With `devices: [0]`
and `workers: 3`, three runs shared one card, each slower than alone, and
nothing said so. The dry run and the run say how many runs will share a card,
and that listing a device twice is how two runs on one card are asked for.

### A study's log holds only the study

**A study's log file is detached when the call that ran it returns.** It was
attached when the study was made and never taken off, so what a Python session
logged afterwards went into that study's `fastmdxplora.log`, and moving the
folder broke logging for the rest of the session. Each call (`explore`,
`setup`, `simulate`, `analyze`, `report`) now logs to the file for its own
length.

### The structure summary counts the first model

**The GUI's structure summary counts what setup will read.** Every model of a
multi-model file was counted, so a 20-model NMR entry showed twenty times its
atoms and its ligand twenty times over. The first model is counted, and the
number of models is given beside it.

### Joining finds a moved study's segments by their record

**Joining identifies a continued study by the prepared system its segments
recorded.** A segment's config names the study it continued by the path it
had, relative to wherever the command ran, so for a moved study it named
nothing and the join fell back to comparing settings. The segment's own record,
found relative to it and checked by content, is read first.

### The GUI adopts only the run a study recorded

**A running study is adopted by the GUI only when its process has the command
the run recorded.** Any `fastmdx` process was taken for the run, so with two
studies running, a stale record whose process number had gone to the other
study's run was adopted, and Stop would have stopped the other study. `fastmdx
resume` uses the same check to tell whether a study is still running.

## [2.5.8] - 2026-09-28

This release closes the GUI to other machines and other sites, and fixes
results that 2.5.7 could get wrong without a warning. Off loopback the GUI
serves only the watched run's results, text from a study is shown as text, a
reply from the Agent alone no longer starts a run, and a page on another site
can no longer drive the GUI. A molecule away from the protein is measured in
its nearest periodic copy; the correlation time no longer misses a slow mode,
so standard errors and withheld verdicts can differ from 2.5.7's where frames
alternate; interaction rows are named by chain; a ligand's pose is matched
atom for atom; a stated cutoff is kept; and umbrella studies, which 2.5.7
refused, run again. Some studies that ran under 2.5.7 now stop with a reason:
a ligand whose net charge cannot be read, a ligand pose the structure holds and
cannot give, and an ion whose alternate locations tie. For services that run
FastMDXplora for other people, the GUI can be served behind a proxy that signs
people in, each release is published as a Docker image, and `fastmdx resume`
carries a stopped study on to its end. AmberTools is now a declared
dependency, and Windows is no longer supported.

### `fastmdx resume` carries a stopped study on to its end

**A study stopped part-way, by a restart, a time limit or a GPU taken back, is
finished by one command.** `fastmdx resume STUDY` reads how far it got and does
what is left, once: nothing if it finished; the analyses and report if
production did; the rest of production from the last sealed checkpoint if it
had begun; the whole study again if it had not. It refuses a study still
running and one that stopped with a refusal, unless the refusal is marked worth
retrying, and it does not discard production it cannot continue. Running it
twice does the work once, so a service can run it whenever a job restarts;
`--json` prints the outcome for a program. The help for
`checkpoint_interval_steps` and the runner's notes no longer say there is no
resume.

### A Docker image with each release

**Each release is published as `ghcr.io/aai-research-lab/fastmdxplora:<version>`**,
beside the Apptainer image on the release page, for services that run
FastMDXplora in containers. It is written from `container/fastmdx.def` by
`container/docker_from_def.py`, so the installation and the checks that fail a
bad build are the Apptainer image's own, and a study gives the same answer in
either. It runs as a user that is not root, with `/workspace` as its home and
working folder. See `docs/hosting.md`.

### The GUI can be served to other people

**`fastmdx gui --hosted` serves the GUI behind a proxy that signs people in.**
It answers only requests carrying the proxy's secret (read from
`FASTMDX_PROXY_SECRET`), only under the names given with `--allowed-host`, and
only inside `--workspace`: every path a request names is read there, one
outside it is refused, and answers show paths as `~/...`, never the server's
layout. It refuses to start without a secret, a name, or with the top of the
file system as its workspace. Nothing changes without `--hosted`. See
`docs/hosting.md`.

### Python continues a study as the command line does

**`simulation.resume_from` naming a study directory was a continuation only on
the command line.** From Python the same config went to the batch layer, which
refused it for naming no system. `FastMDXplora(config=...).explore()` now
extends the study in place as `fastmdx explore` does, with `duration_ns` the
total and `extra_ns` an amount more, returns one result for the study, and a
dry run says what it would run. A segment that fails is reported as a failed
simulation rather than as a join that could not be made.

### A ligand pose the structure holds and cannot give is refused

**With `ligand_pose: auto`, a structure holding a residue of the ligand's name
whose pose could not be taken fell back to the supplied file's coordinates**:
a different atom count, bonds that do not match, fewer copies than ligands,
or a structure that would not read. On a complex that starts the ligand away
from its site, the seventeen-Angstrom failure, with a log line to say so.
Setup now refuses (`setup.ligand.pose_unavailable`) and says to use
`ligand_pose: file` where the file's pose is the one meant. The file's pose
still stands where the structure holds no residue of that name, or where
there is no structure at all.

### One segment number is one folder

**`segment-1` and `segment-001` were both segment one.** The join held
whichever listed later and a continuation resumed from whichever it met
first. Two readers also rebuilt a segment's folder from its number as
`segment-NNN`, so a folder named `segment-1` was counted and never read: its
production was left out of what was done, and a killed one's frames were not
trimmed. Two folders with one number are refused
(`simulation.resume.segment_named_twice`) with both named, and every reader
uses the folder it found.

### The Agent is told one thing, whichever way it is asked

- **Attempts.** The command line gave the Agent three attempts in all and
  its help called them corrections, which would be four; the browser and
  Python gave four. It is three in all, the first included, everywhere.
- **Continuing a study.** The prompt told the Agent to continue a study by
  naming it in `resume_from`, with `duration_ns` the total production it
  should end with. The browser's run status handed it the raw checkpoint
  form instead, with `duration_ns` the amount more, which ran as a separate
  study and joined nothing. The browser now offers the study form. A config
  continuing a study is run inside that study, its segments joined and its
  analyses rerun, and the GUI watches the study while it does: it had
  watched a new, empty folder and marked the run failed. The config is kept
  under the workspace's `continuations/`, so the study's own record of how
  it was started is not replaced.

### The records and pages say what happened

- **The methods said each heterogen decision was recorded in
  `setup_parameters.json`; it was only logged.** The decisions, with their
  reasons and copies, are now written there as `heterogen_decisions`, and the
  sentence appears only where they are.
- **The report's settings list said "Production MD was performed" of a study
  that ran none** (`duration_ns: 0`).
- **The GUI showed studies that finished as failed.** Every study was held to
  a prepared system in its own `setup/` and a finished simulation, so an
  analysis of a supplied trajectory, a setup-only study, a run given
  `setup_from` and a study of several runs failed on exit; a run the GUI
  adopted was judged by a Manifest `status` that does not exist. A study is
  now held to the phases it recorded, and a failure names the phase or the
  runs that failed.
- **A slide deck that could not be written was said at debug level and
  recorded nowhere.** It is recorded in `not_produced.json` beside a missing
  PDF, each entry with the code `report.format.unavailable`.

### Each sugar and each ion is judged by its own bonds

**A free sugar was discarded as a glycan when another copy of its name was on
an asparagine.** Whether a sugar belonged to a glycan was decided per residue
name, and an inner sugar counted as glycan whenever the structure was
glycosylated anywhere, so a NAG in an active site beside a glycosylated
asparagine, or a lactose bonded only to itself, was removed without a
question. The glycan is now followed from the protein, sugar by sugar,
through the LINK records; a component with glycan copies and free copies
stops and names both. **An ion LINKed only to a water was kept as
"coordinated by the protein"**, 30 A from it: a LINK now counts only to a
partner that stays in the system, and the reason names it. **An NMR entry's
heterogens were counted once per model**, so a zinc read as twenty atoms and
setup asked for an SDF; only the first model, the one prepared, is read.
Present in 2.5.6 and 2.5.7.

### A moved study still finds the system it simulated, and only that one

**A run given `setup_from` recorded the prepared system by path alone, as it
was typed.** Moving or copying the study, or fetching it to another machine,
left re-analysis, the report and replica comparison unable to find it, and a
different prepared system at the old path was used without a word: its
ligand chemistry and atom count described atoms the run never simulated. The
run now records the system as given, as resolved, relative to itself and by
the SHA-256 of its `system.xml`, finds it relative to the run first, and
refuses a system whose content differs (`analysis.data.not_this_system`). A
campaign's manifest lists members relative to the campaign, and aggregation
and the comparison report read them that way. The GUI and the cross-tool
comparison read the setup record of the system a run simulated rather than
the run's own `setup/`, which a run given `setup_from` does not have. Present
in 2.5.6 and 2.5.7.

### A ligand's pose is taken atom for atom

**With the pose taken from the structure, the supplied file's heavy atoms took
the crystal positions in the order the two files happened to list them.** Only
the count was checked, so two files listing the atoms differently put atoms
on each other's places: a C-C bond of 1.5 A came out at 3.0 and 4.5 A with no
error, since the clash check measures the ligand against the protein, not
against itself. Each atom now goes to the crystal atom of the same element
bonded to the same neighbours, the crystal's bonds read from its geometry;
where symmetry allows more than one answer, the one that fits the supplied
geometry best is taken. A residue whose atoms cannot be matched that way is
not used as the pose: `ligand_pose: structure` refuses, `auto` keeps the
file's coordinates and says why. Present in 2.5.6 and 2.5.7.

### `duration_ns: 0` equilibrates and stops

`duration_ns` is the production length, so zero now means no production: the
study is set up, minimised and equilibrated, and ends there. The runner read
zero as unset and ran the default 2 ns, while the cost estimate counted none.
The analysis phase of such a study is recorded as skipped, with the reason,
rather than as completed, and the methods paragraph says no production was
run instead of describing coordinates that were never written.

### A ligand charge that cannot be read is refused

**A supplied ligand whose net charge could not be read went ahead as
"unknown", and a stated `ligand_net_charge` went into the record unchecked.**
Formal charges in an SDF or MOL2 are whole numbers, so failing to sum them
means the file was not read as the chemistry it describes, and the check that
refuses a stated charge the file contradicts was skipped in exactly that case.
Setup now refuses with `setup.chemistry.charge_undetermined` and says to check
the file's hydrogens and formal charges. Present in 2.5.6 and 2.5.7.

### A stated zero equilibration is zero

**`npt_duration_ns: 0` ran a nanosecond of NPT and recorded NVT.** The runner
read a zero equilibration length as unset and ran the default, while the
ensemble resolver, the cost estimate and the run's record read it as no stage:
the record said constant-volume production of a run that produced at constant
pressure. `nvt_duration_ns: 0` ran the default 500 ps the same way. A stated
zero is now zero everywhere, as `npt_steps: 0` always was. Present in 2.5.6 and
2.5.7.

### Re-analysing an older run keeps the version that produced it

**A Manifest merged onto one from before phases recorded their version lost
it.** Re-analysing a 2.5.4 run under 2.5.7 left `"version": "2.5.7"`, no
`versions_seen`, and nothing saying the trajectory came from 2.5.4. A phase
carried over without `produced_by` now gets `{"version": <the version that
wrote the Manifest it was in>, "inferred": true}`, and `versions_seen` keeps
every version recorded before, including one whose phases have all been
re-run since.

### An interaction is counted for the chain it happened in

**`pl_interactions` added the same residue of two chains together.** Its
residue rows and pair rows were named by residue name and number alone, so on
a dimer the frames in which a ligand touched SER45 of either chain were one
row with one occupancy, and 184 and 184A of one chain merged the same way.
Rows are now named by chain where there are several (`A:SER45`) and by
insertion code (`GLY184A`), as `pl_contacts` already named them, from one
helper for both. A single chain without insertion codes reads as before.
Present in 2.5.6 and 2.5.7.

### Frames that alternate no longer read as independent

**A slow correlation under a fast, alternating one was invisible.** The
statistical inefficiency summed the autocorrelation lag by lag and stopped at
the first lag that was not positive. A stiff restraint sampled more slowly
than the mode it restrains makes consecutive frames anti-correlated, so the
sum stopped at lag one and every frame counted as independent: on a series
whose true inefficiency is 120 it returned 1.0, and the halving test then
called the correlation resolved. 21 of the 35 windows of the benzamidine
unbinding study reported a correlation time they could not have measured. The
sum now runs over adjacent pairs of lags (Geyer's initial positive sequence),
which recovers the slow part and gives the same answer as before where
nothing alternates. Standard errors, block lengths and the resolved verdict
all follow. The message withholding an error now quotes the replica
calibration: one run's error was about ten times smaller than the spread of
ten replicas. Present in 2.5.6 and 2.5.7.

### A molecule away from the protein is measured beside it

**A ligand that had left the pocket could be measured a box length away.**
Loading a trajectory made every solute molecule an anchor, and an anchor
stays in whichever periodic copy the engine wrote it. The radius of gyration,
SASA or RMSD of a selection holding such a ligand was then measured from the
wrong copy: on the T4 unbound control, 150 of 2,000 frames, the radius of
gyration of protein and benzene off by up to 0.028 nm. The protein and nucleic
chains now anchor, and every other solute molecule is moved to the copy
nearest them, searched exactly, in any box shape. A bound ligand is unchanged.
Present in 2.5.6 and 2.5.7. The choice of anchors also works on the older
MDTraj that Python 3.10 installs, where asking whether a residue is nucleic
raises, and if the placement fails the molecules are still made whole.

### Off loopback, only the run's results leave the machine

**2.5.7 bound beyond loopback served the Agent's conversations, and with no
run open, text files under the folder the GUI was started in.**

The conversation routes are refused off loopback, but 2.5.7 keeps a study's
conversations inside it, at `agent/conversations/`, and `/artifacts/`,
`/api/file-text` and the file list served everything in the study. With no
run open, `/api/file-text` read under the workspace, which is wherever
`fastmdx gui` was typed; from a home folder that reached the API key
the Agent stores in `~/.config/fastmdxplora/model.json`. 2.5.6 had neither.

Off loopback every GET is now refused unless it is listed, as every POST
already was; the list is what watching a run needs. Files are served there
only from the run being watched, only from a folder FastMDXplora wrote, and
never a hidden file or the Agent's conversations, which the file list no
longer offers on loopback either. The Files preview reads the run being
watched, never the workspace. A viewer off loopback can no longer have the
preview or the playback rebuilt, or ask for more frames than the server was
started with. A dashboard on loopback, the default, was not exposed.

### Text from a study is shown as text

**A name in a study could run script in the GUI.** The report page and the
Files preview rendered Markdown with its raw HTML, and a link could be
`javascript:`. A report quotes the names a structure file and a config
give, and the preview renders any `.md` in a study, so a name carrying
`<img onerror=...>` ran as the GUI, which can start runs and read the
Agent's conversations; the overview loads the report, so opening the study
was enough. A link in the Agent's reply could close its own attribute and
add a handler. An HTML file in a study was shown in an unsandboxed frame,
with the GUI's standing.

Raw HTML in Markdown is now shown as written, and a link or image goes only
to the web, to mail or within the study; the PDF is rendered the same way,
so a name cannot have WeasyPrint fetch or attach a local file. A reply's
link ends at a quote. HTML, SVG and XML files from a study are served, and
framed, in a sandbox of their own: their scripts run and cannot reach the
GUI. The report's interactive page, opened from the GUI, therefore no
longer remembers its card sizes between visits. Present in 2.5.6 and 2.5.7.

### A model's reply alone does not start a run

**In the GUI's Agent, `DO: run` in a reply pressed Run.** The only rule
against acting unasked was in the prompt, and the model reads the files a
person attaches, so a file could tell it to start work on the machine. The
server now reads the person's own message: a plain instruction, such as *run
it* or *go ahead*, runs as before, and any other `DO: run` asks *Run the study
above? Say yes.* and waits, as a stop always has. Present in 2.5.6 and 2.5.7.

### A page on another site cannot drive the GUI

**Any website open in the person's browser could use the GUI on loopback.**
A browser sends requests to `127.0.0.1` for any page, and the server
answered whatever reached it: a form posted as text/plain could switch the
served folder, store a model and key, or start a run, and a name made to
resolve to `127.0.0.1` let a page read the answers, conversations included.
On loopback the server now answers only to a loopback name, and it refuses a
POST whose `Origin` is not its own and an API request the browser marks as
cross-site. Scripts and `curl`, which send no `Origin`, are answered as
before. Present in 2.5.6 and 2.5.7.

### A ligand is given its charges on a fresh install

**A fresh conda-forge install of 2.5.7 could not parameterize any ligand.**

A ligand parameterized with an OpenFF or GAFF small-molecule force field,
which includes the default stack, takes AM1-BCC partial charges, and the
OpenFF toolkit computes them by calling AmberTools' `sqm`. conda-forge's
openff-toolkit no longer depends on AmberTools and FastMDXplora never
declared it, so a new environment had nothing to compute them with. Setup
repaired and solvated a protein-ligand system and then failed with the
toolkit's own error, "No registered toolkits can provide the capability
assign_partial_charges", which names neither the charge model nor the
package that was missing.

AmberTools is now a run dependency of the conda-forge package, and is in
`environment.yml` and the container image, whose build charges a small
molecule and fails if it cannot. `fastmdx info` reports **AM1-BCC charges**,
naming AmberTools or OpenEye where one will compute them and
`conda install -c conda-forge ambertools` where nothing will; `info --json`
carries the same row, so `fastmdx remote` counts a machine without it as not
ready and adds AmberTools to that environment. Where nothing can compute the
charges, setup refuses as soon as it knows the study has a ligand, before
PDBFixer or solvation, with `setup.environment.charges_unavailable` and the
install command. A study without a ligand is unaffected. From PyPI,
AmberTools has to come from conda-forge alongside the OpenFF toolkit.

### AmberTools is found without activating the environment

The OpenFF toolkit looks for AmberTools on `PATH`, once, when it is first
imported. Running the environment's Python by its full path, as a script, a
batch job or a command sent over `ssh` does, left the environment's own
programs off `PATH`, so AmberTools was installed and a ligand still could not
be given charges. Importing FastMDXplora now puts the directory holding the
running interpreter's programs at the end of `PATH` when it is missing.

### Windows is no longer supported

Continuous integration, the package metadata and the documentation now cover
Linux and macOS only, because AmberTools, which every ligand needs for its
charges, has no Windows build. The classifiers name Linux and macOS in place
of "OS Independent", the Windows legs are gone from the test matrix, and the
installation guide says Windows is not supported. `fastmdx info` states the
platform, and on Windows says plainly that it is not supported; nothing
refuses to run there.

### An umbrella study runs again

**2.5.7 refused every umbrella study before it started**, saying "`from` is
missing". Each window was checked as though a person had written it, after
the study had been expanded into windows that carry a centre and an index in
place of the study's `from`, `to` and `n_windows`. The study is still checked
as it was written, before it is expanded; the windows made from it are not
checked a second time. Present in 2.5.7 only.

### An occupancy tie is decided by one rule

**An ion written at two alternate locations of one residue took the first
where they tied**, and the higher however slight the lead, while the same tie
between two residues, or between a ligand's conformations, stopped setup. It
now stops too, and a lead of less than 0.10 is a tie for all three. **The
0.10 tolerance was compared in floating point**, so occupancies of 0.55 and
0.45 resolved while 0.60 and 0.50 tied; both differ by 0.10, and both now
resolve. Present in 2.5.6 and 2.5.7.

### A stated cutoff or switch is kept

**`nonbonded_cutoff_nm: 1.0` written in a config was ignored for CHARMM36.** The
schema handed over 1.0 nm and a switching function whether or not anybody wrote
them, so setup could not tell a stated 1.0 nm from silence: the run used the
force field's 1.2 nm, and a stated `use_switching_function` was replaced by the
force field's either way, each with only a log line. The record kept the
schema's 1.0 nm, so the methods paragraph of a CHARMM36 run cut off at 1.2 said
1.0. Both settings now default to unset: the force field decides only then,
what it decided is recorded in `setup_parameters.json` and
`resolved_config.yml`, and a stated value is kept even where it equals the
force field's own. The GUI offers the switch as default, on or off rather than
a checkbox that read "off" for a run that switched. Present in 2.5.6 and
2.5.7.

### The banner shows a Python study's own setup

The run's opening banner read its setup values only from a config named on the
command line, so a study given from Python announced pH 7.4 and the automatic
force field while it prepared at the pH and with the force field it was given.

## [2.5.7] — 2026-09-24

This release is for running a study where the compute is, and for carrying on
one that has already run. `fastmdx remote` inspects a machine over your own
ssh, installs there once you confirm, sends a study and brings it back, and a
study can now be resumed or extended in place and stay one study, joined and
reanalysed over its whole length. Structures are read as their authors
deposited them: the biological assembly from REMARK 350, mmCIF as mmCIF, and
each residue named by its chain and insertion code. The GUI holds more than
one study, lets a run outlive the server, and keeps the Agent's conversations
with the study they are about. Several defects in 2.5.6 that changed what was
simulated or reported are fixed, the most consequential being coordinated
metal ions missing from the prepared system, and a network exposure in two
GUI routes added during this cycle is closed before release.

### Off loopback, the dashboard answers only what it lists

A dashboard bound beyond loopback (`fastmdx gui --host`, or
`--dashboard-host` on `explore`) has no login, so what it answers there is
the whole of its security. It refused a list of POST routes and answered the
rest, and `/api/explore/switch`, added with Load study, was not on the list.
Anyone who could reach the port could re-root the server onto any folder on
the host shaped like a study, after which that folder's files were served
through `/artifacts/` and `/api/file-text`; the route's two error messages
also said whether a path existed. Stored Agent conversations could be read
through `GET /api/agent/conversation` and `/api/agent/conversations`.

Off loopback every POST is now refused unless it is listed as open, so a
route added later is refused by default. The list holds only `/api/config`,
which builds a config from the posted form and reads no file. The
conversation reads are refused there too. Neither route is in 2.5.6, so no
release was exposed, only installs of the development branch between those
routes and this fix. A dashboard on loopback, the default `127.0.0.1`, was
never affected.

### A coordinated ion reaches the prepared system

**2.5.6 prepared structures with coordinated metal ions without them.**

Under the default `heterogens: auto`, a lone ion the classifier decided to
keep, a catalytic zinc or the structural calcium of trypsin, was logged as
kept and then removed by PDBFixer with every other heterogen, because the
filtered structure that carries kept components to PDBFixer was never written
for it. The prepared system lacked the ion, and the study simulated an empty
site. With the ligand supplied as a file, the structure's ions were not
considered at all and went the same way, unreported.

The filtered structure is now written before anything can return, holding
exactly the copies the decisions keep (and crystallographic water, where
asked for), and the setup record lists the ions kept. A supplied ligand file
no longer changes this: its path decides the ions by the same rules, refuses
an ion the structure does not determine as the auto path does, and reports
what the filter left out. Trypsin keeps its calcium beside a benzamidine file
as it does without one.

Split ion sites are decided site by site. An ion modelled at alternate
locations within one residue is one ion, at its location of highest
occupancy, and no longer asks for an SDF. Copies in separate residues were
put into one group whenever any two of the same element lay within 1.5 A, so
two split zincs 20 A apart were refused as one four-copy site or lost a site,
and a site that resolved kept the copy first in the file while the log named
the copy of higher occupancy. Copies now form sites by connectivity, each
site keeps its copy of highest occupancy or stops on a tie, and only that
copy reaches PDBFixer.

### A placed ligand's hydrogens turn with it

When a ligand's pose is taken from the structure, the heavy atoms of the
supplied SDF or MOL2 are moved onto the crystal coordinates. The hydrogens
were then shifted by the displacement of the first heavy atom alone, with no
rotation, so wherever the file's frame differed from the crystal's the X-H
bonds came out several angstroms long. Ligands placed this way in 2.5.6 began
minimisation with their hydrogens misplaced. Each hydrogen is now placed from
the heavy atom it is bonded to (the nearest heavy atom where the file has no
bonds), turned by the Kabsch rotation that fits the file's heavy atoms onto
the structure's.

### A named prepared system is the one simulated, and is checked

A run given `simulation.setup_from` still ran setup when setup was in its
plan. Each run of a replica sweep solvated a box it never simulated, and the
setup record beside it described those atoms rather than the ones simulated.
With setup excluded, the analyses and the report found no setup record at
all, so the protein-ligand interactions perceived the ligand's chemistry from
its coordinates instead of reading it from the file it was prepared from. The
formal charge was among what was perceived, and it decides every salt bridge,
so interaction tables from such runs can change.

Setup is now dropped from the plan when `setup_from` names a prepared system.
The log says so, and the manifest records the setup phase as skipped, with
`taken_from` naming the system simulated. The analyses, the report and the
Agent's staged run read that system's setup record, and the interaction
record carries the formal charge it was judged with.

A study whose runs share one prepared system reused it whenever one existed,
so a re-run asking for pH 5.0 simulated every window in the pH 7.4 system
prepared before while its resolved config said 5.0. What the shared system
was prepared from is now recorded beside it. A mismatch is refused as
`setup.prepared.mismatch`, naming the settings that differ, and
`--force-overwrite` prepares it again. A shared system prepared before this
release has no record, and is reused with a warning.

### Splits and reports follow the ensemble production ran in

Whether production has a barostat decides the caveat a study split into
segments carries, since the barostat's adaptive move size is not in a
checkpoint and re-adapts after every join, and it decides what the report
says was simulated. In 2.5.6 both read the wrong evidence.

The split verdict read `pressure_bar` and `pressure_atm` from the config. A
default study names neither and produces at constant pressure, so a default
study split into segments joined with no qualification, while a resolved
config always carries a pressure, so a constant-volume continuation was
qualified. The verdict now asks the resolver the runner uses, and a queued
study records the caveat only when it is split.

The report's settings list gave the ensemble as `None`, and the methods
paragraph and the slides described production as NPT at a pressure whether or
not a barostat ran, so an NVT production was reported as NPT. The runner now
records the ensemble production ran in under `resolved`, and the settings
list, the methods text and the slides read it, stating a pressure only where
a barostat ran.

### Restraints are released in stages whether or not the run is watched

With `simulation.restrain` set and `live_telemetry: false`, NVT and NPT
equilibration ran through a stage runner that took no progress callback. The
restraints were held at full strength through both stages and released all at
once as production began, rather than stepped down through
`restraint_release` during equilibration. Runs made that way in 2.5.6 started
production from a solute let go in one step. Both stage runners now drive the
release ladder.

### Studies run on other machines

`fastmdx remote` reaches a workstation or a cluster with your own ssh and
`~/.ssh/config`. A study's Config never names a machine; the records are kept
with your other settings.

`fastmdx remote --machine NAME` inspects and records what the machine has:
GPUs and the CUDA version its driver supports, conda and every environment
holding FastMDXplora (under the base, `~/.conda/envs`, `envs_dirs` in
`~/.condarc` and `CONDA_ENVS_PATH`), Apptainer, SLURM partitions, scratch,
free space and internet access. It asks the installation matching this
computer's code what it can load, through the new `fastmdx info --json`. A
release matches by version; a checkout matches only by commit, with no
uncommitted changes on either side. Inspecting changes nothing on the
machine. Where the machine is not ready, it prints the plan: a conda-forge
install with `cuda-version` pinned to what the driver supports, a checkout
brought to this computer's commit with `git fetch` and `merge --ff-only`, or
a backend added to an environment that cannot load it.

- `remote install` runs that plan once you answer yes at the terminal. There
  is no flag to skip the question.
- `remote send -c study.yml` checks the Config here, refuses a machine not
  holding this computer's code, copies the Config and every file it names,
  and starts `fastmdx explore` there: as a detached process group on a
  workstation, or as an `sbatch` job asking for a GPU on SLURM
  (`--partition`, `--time`). `--dry-run` shows what would be sent.
- `remote status` gives each job's exit code, scheduler state, stage, share
  of its planned steps, and the last lines of its log.
- `remote fetch` refuses a job still waiting or running, brings the run
  folder back without trajectories and checkpoints unless `--with-trajectory`
  is given, and checks that the manifest names the code that sent it.
- `remote cancel` stops a job and leaves its folder; `remote forget` removes
  a machine's record; `fastmdx remote` alone lists machines and jobs without
  connecting.

### A structure is simulated as its biological assembly

**A structure given without `chains` may now simulate different chains from
those 2.5.6 simulated.**

A deposited entry holds the asymmetric unit, which is what the crystal
repeated rather than what the molecule is. Every deposited chain was
simulated whatever REMARK 350 said, so 1AKE ran as two copies of a monomer,
1HHO as half a haemoglobin and 1STP as a quarter of streptavidin. Where no
`chains` are named, setup now takes the authors' assembly before a
software-predicted one. Among assemblies holding the same sequences and
heterogens it picks the one needing least modelling (fewest missing residues,
then fewest residues missing atoms, then the lower mean alpha-carbon
B-factor) and says why. Where they hold different things it stops with
`setup.structure.assembly_ambiguous` and names each with the `chains` that
selects it.

An assembly the symmetry operators build beyond the deposited chains is
built. Each copy gets chain IDs of its own, with its own heterogens and its
own SEQRES, SSBOND and LINK records, so PDBFixer finds the same missing
residues in every copy, and copies that land on one another are refused. The
assembly chosen is recorded in the setup record, and naming `chains` selects
chains as before.

### An mmCIF file is read as mmCIF

A `.cif` given to setup was copied to `input.pdb` and read as PDB text, so
every one failed. It is now converted to the records setup reads, from the
mmCIF categories that hold them, with the original kept beside it as
`input.cif`. An entry RCSB serves only as mmCIF is fetched as mmCIF, and a
structure larger than the PDB format can hold, which setup works in, is
refused as `setup.structure.too_large`. Checked against four entries
deposited in both formats.

### A residue is named by its chain and insertion code

**Per-residue tables of structures with more than one polymer chain gain a
chain column, and their labels read `A:13`.**

The deposited number alone named every residue. On a structure with several
copies of one chain, per-residue SASA could not be tabulated, and RMSF,
secondary structure, dihedrals, order parameters, contacts and the B-factor
comparison wrote tables in which one number meant several residues. The
trajectory topology was written through MDTraj, which drops insertion codes,
so trypsin's 184A and 184 shared a number in every file the analyses read,
and per-residue SASA failed on every trypsin run.

The topology is now written by OpenMM with the deposited IDs kept. Residues
are labelled by chain where there is more than one polymer chain, and by
insertion code where the structure has any, with an insertion column and
labels like `184A`. A single chain without insertion codes is written exactly
as before. The report's region highlights and the dashboard read both forms.

### A study is continued in place, and stays one study

A run that stopped short, or finished and needs longer, can be carried on as
the same study. `simulation.resume_from` naming a study directory continues
it: the extra production runs as the study's next segment, `segment-001`
onward inside the study folder, every finished segment is joined into one
trajectory, and the analyses and the report are rerun over the whole of it.
`simulation.extra_ns` asks for that much more production and `duration_ns`
beside it for the total the study should end with; with neither, the
remainder of the study's own plan runs, which is resuming. The flags are
`--resume-from` and `--extra-ns` on `simulate`, prefixed on `explore`. A
checkpoint file given to `resume_from` is still the raw mechanism underneath,
starting from those coordinates and joining nothing, which is what a
segmented campaign wants.

The study's analysis and report are replaced, since they described a shorter
trajectory, and the segments themselves are never touched. A continuation
reuses its parent's prepared system and inherits its identity, so the check
that joined segments belong to one study rests on the solvated box they share
rather than on settings resolved twice. Segments are joined against the
trajectory's own topology, so a run that saved a subset of atoms joins. A
continuation analyses its own joined trajectory, not the parent's file named
in the parent's config, and playback plays the joined trajectory. A study
whose plan is met says so, and names the setting that goes past it.

Every checkpoint has a sidecar, `checkpoint.chk.json`, giving the stage,
step, ensemble, temperature, timestep, frame interval and study, and whether
the run finished. A plan that would minimise or equilibrate a production
checkpoint again, or continue it at another timestep, is refused; a
checkpoint without a sidecar loads as before, with a warning. Every
checkpoint is sealed as it is written, the checkpoint and its seal written as
a pair and renamed into place, so a kill cannot leave a whole checkpoint that
cannot be shown to be whole. `resume_unsealed` accepts a checkpoint with no
seal, one written by hand or by an earlier version.

A killed run is resumed from its last checkpoint, and the frames it wrote
after that checkpoint are left out of the join, so the pieces meet rather
than overlap; where those frames cannot be counted, the join is refused. The
checkpoint interval is rounded up to a multiple of the frame interval, a
continuation keeps its parent's frame interval, and a join refuses segments
written at different spacings. A study extended a second time resumes from
its highest-numbered segment's checkpoint and counts production across every
segment, on the command line and in the continuation the Agent is offered in
the browser; development builds before this ran the first extension's span
again and held it twice in the joined trajectory.

### A run outlives the server, and a server adopts it

A run started from the GUI sat in the terminal's process group, so Ctrl-C on
the server killed a day-long simulation mid-step along with it. The run is
now its own session and survives the server. Stop still stops it, and on
shutdown the server says what is still running, where, and how to stop it.

The run records its process ID in the study folder at start and removes it on
exit, so a run started from the command line can be adopted too. A server
opened on that folder, at launch or through Load study, checks that the
process is alive and is this run, then holds it: the sidebar says running,
progress shows, and Stop reaches it. A process is judged by what it runs, the
`fastmdx` entry point, the `fastmdxplora.cli` module or the study named as an
argument, and never by the interpreter's path, which inside a conda
environment named `fastmdxplora` matches any Python. A process whose command
line cannot be read is not adopted, since Stop might then reach whatever the
operating system gave the number to. On Windows, liveness is read through
`OpenProcess` without signalling the process, the command line through
`Get-CimInstance`, and a slow answer is asked for again in the background
every two seconds for a minute.

### The GUI holds more than one study

The GUI was bound to the folder given at launch. Load available study, in the
study block, opens the folder picker and switches the dashboard to another
study's output, refusing a folder that is not one. Another study can be
viewed while a run goes on: the study block reads top-down as loaded, running
and available, the running study shows its progress with a View button back
to it, and Stop reaches it from any page. A folder that is not a run says
what it is, the runs one level down or nothing run yet, rather than being
described as a run with its telemetry off.

A study of several runs, as a sweep writes under `runs/<id>/`, is shown as
one. Its root lists each run with where it stands and a way in, a run names
its study and its swept values with a way back, and the sidebar shows seven
runs, the running ones first, with More adding three at a time. The Report
page at the root serves the batch comparison once every run has completed,
and before that a table of what the finished runs settled on and how many are
still to come.

### The output folder is named for its system

**A default output folder is now
`fastmdxplora_<system>_study_<UTC timestamp>`.**

`fastmdxplora_output_20260919_022007` said nothing about what it held, and
two of the places that named folders used a fixed name with no timestamp, so
a second run could land in the first run's folder. One rule now names every
default folder, for the orchestrator, the batch explorer, the command line
and the GUI's launch: `fastmdxplora_1UAO_study_20260919022007`, or
`fastmdxplora_study_<timestamp>` with no system. The browser no longer names
a folder; the server applies the rule with the system it knows.

### A file is read beside the work

The side panel's preview reads every type that can be attached to a message
for the Agent, over one list, and is confined to the run's own folder. It has
two modes, and remembers the choice. Code is the file's bytes with line
numbers, and the default, because somebody checking a config wants the file.
View renders by type: a sortable table for CSV and TSV, a collapsible tree
for JSON, folds by indentation for YAML and OpenMM's XML, Markdown by the
same function as the Report page, atoms, residues and chains before a
structure file's text, the name, atom count and bond count of an SDF or MOL2,
and a log coloured by level. What is rendered is escaped first, and a `.py`
is Code only. The header gives the file's size, line count and digest, a file
past 200 KB shows its head and tail and says how much of the middle is left
out, and a PDF fills the preview.

The Files page is the catalogue. View opens a file in the panel, Open is
offered only for what the browser shows itself (a PDF, an image, an HTML
page), and Download and Copy path always. Its list holds while a run writes
to the folder, where a live frame deleted between listing and reading used to
fail the whole request, and a fold that was opened stays open across polls.

### The Agent's conversations are kept with their study

A conversation lived only in the browser's memory, and a refresh emptied it.
Conversations are now stored by the server, one file each, inside the study
they are about at `<study>/agent/conversations/`, so copying a study carries
the conversations that made it; one about no study is kept at the workspace
level. New starts a fresh thread and keeps the last. Conversations lists them
grouped by study, the loaded one first, and deleting one is asked for and
never a side effect. Opening a conversation from another study loads that
study first, and a conversation that launches a run moves into the study it
created.

A file can be attached to a message with **+**: text types only, at most six
to a message, a file past 200 KB cut to its head and tail. The transcript
records each file's name, path, size and digest, not its bytes, and the Agent
is told to cite a file when it uses it.

The Agent sees what the sidebar shows: the step, the fraction complete,
elapsed and remaining time, simulated time and speed, and the active run's
resolved config, from which it copies settings rather than inferring them
from the run's numbers. Asked to continue a stopped study, it is handed a
config planned from the record and sets only the length. A stop it asks about
is recorded as a question, and the stop only once confirmed. A system named
in words is written as its identifier and the identifier named back, so a
wrong one is visible, and an unknown name is asked about. It calls itself the
FastMDXplora Agent and, asked, names the engine chosen in Settings.

### The report says what it measured

**The Convergence table's count of adequately sampled observables may fall.**

The table judged adequate sampling at five independent samples while the
report's prose and the Agent used ten, so rg at 8.3 was adequate in the table
and not in the section above it. All three read the one bar in
`statistics.py`, which is ten.

Read against a real study's report, several lines are fixed. FastMDXplora and
the libraries it calls are separate sentences, and the Tools sentence names
eleven libraries rather than five, adding NumPy, SciPy, matplotlib, pandas
and scikit-learn, any of whose versions can change a number. Every setting
used fills in what the given settings determine, production steps from the
duration and timestep, durations from step counts and the pressure in both
units, rather than printing `None`, and empty parameters are dropped. The
residue count separates protein residues from ions and cofactors. Every
analysis section opens with a sentence saying what its figure shows, and the
summary figure has one panel per analysis, up to twelve, where it named
twelve files of which two exist only in per-residue SASA mode.

The record holds more. `resolved_config.yml` is written before the first
phase and again at the end, so a run in progress or stopped has one.
`setup_parameters.json` records the periodic box: its vectors, perpendicular
widths, the smallest of them, and its volume. A PMF whose figure cannot be
drawn says so, and that `pmf.json` is unaffected. A PDF refusal names every
missing library at once, and the Report page no longer says the PDF is
missing after a later run made it.

### The phase lists have one name everywhere

**`include` and `exclude` at the top of a config are now `include_phase` and
`exclude_phase`.**

They read as the same thing as `analysis.include` and `analysis.exclude`,
which choose analyses. The phase lists are `include_phase` and
`exclude_phase` in the config, `--include-phase` and `--exclude-phase` on the
command line, the same in the GUI, and `explore(include_phase=...)` in
Python; the analysis lists keep their names. The earlier spellings are still
accepted everywhere, until the release that removes every earlier spelling at
once, and both spellings given with different values are refused rather than
guessed between. The places that dropped a phase list and ran more than
asked, among them the staged runner of a budgeted study and a config opened
in the GUI form, now keep it.

### Every setting reaches a study through every interface

Each of the 125 settings is carried with a non-default value through the
command line, `cli_command`, `python_script`, the GUI payload, the page
itself in a browser and the resolved config, and compared. The few that do
not survive are listed with the reason, and a new gap fails the suite. Among
the gaps it found and closed:

- `--sweep AXIS=VALUES`, once per axis, runs a study over several values of a
  setting from the command line, and the GUI's run builder gains rows of a
  setting and its values. Both read values through one function.
- A block setting (`umbrella`, `steered`, `metadynamics`) can be given on the
  command line as a YAML mapping, as can `analysis.options` and
  `report.region_highlights`, and a setting declared int-or-float is read as
  a number.
- `--agent`, `--agent-model` and `--budget-hours` are flags on `explore`, and
  a boolean flag has both directions, so `--no-explain` reaches the study.
- `cli_command` and `python_script` now say `verbose`, `explain` and the
  execution block, write a block as JSON rather than a Python repr, and hand
  a study with a sweep, several systems or an execution block to the API
  whole.
- A study opened in the GUI form keeps its phases, its sweep, `explain`,
  `verbose` and its execution block, so a parallel study reopened and started
  again no longer runs sequentially.

The GUI's unused second launch path, `/api/explore/defaults`,
`/api/explore/validate`, `/api/explore/config` and `/api/explore/start`, is
removed. The launch that remains refuses before starting a process when the
chemistry stack it needs is not installed.

### The Python API validates a study as every other route does

A system passed to the Python API with a separate options mapping reached
the phases without validation, so a misspelled `duraton_ns` ran the default
duration and a temperature of -50 K was planned as given. It now passes the
same validator as a configuration file, the command line and the GUI,
before anything is created. So do the settings given to a single phase:
`setup()`, `simulate()`, `analyze()` and `report()`, and the `fastmdx` phase
commands built on them.

### Python 3.10 is the floor

`requires-python` is `>=3.10, <3.14`. OpenMM's last release with a Python 3.9
wheel was 8.1.1, so a 3.9 install could not simulate, and 3.9 reached end of
life in October 2025; refusing at install is clearer than installing what
cannot run.

### The frame, from using it

The browser opens once the server answers, where on a finished study's folder
it arrived early and showed "unable to connect". Folding either side column
gives its width to the centre, which stays centred with both folded. Page
headers are one sticky row, and the Builder tab is Config. The Agent's
composer sits at the foot with its buttons centred in Chrome and Firefox
alike, its controls (the mode, Conversations, New) under it, and a message is
edited in place. One Output button opens the folder and copies its path, Cite
sits in the settings popup beside the version, and the log's "why" filter
shows the explanations, which had never been written to the log. A browser
tab closed mid-request is not logged as a route failure.

### Smaller fixes

- The gate that keeps the fraction of native contacts, Q, off chains too
  short for tertiary contacts used a separation of 4 whatever was set, so Q
  was planned where it then failed or left out where it would have run. The
  analysis plan now receives the per-analysis options.
- A failed run closes its trajectory and energy files. OpenMM's reporters
  have no `close()`, so nothing was closed on any path, and a sweep run in
  one process kept both open for every run that failed. A figure whose
  drawing or saving fails is closed too.
- `fastmdx info` survives a backend that ends the interpreter on import: that
  backend is reported broken, with how the interpreter ended, and the rest
  are probed in a fresh process.
- A missing preferred platform names only the plugin failures that explain
  it; the rest go to the debug log.
- A molecule alone in a periodic box is made whole, where imaging raised
  because MDTraj anchored on no molecule. Seeding and the cross-tool
  benchmark reached this.
- Parallel runs are given the device with the most room, where a run's place
  in the queue could leave two runs on one card and the other idle. A device
  listed twice has room for two.
- The preview reads a file's line endings as text does, so Markdown on
  Windows renders as it does on the Report page.

### Housekeeping

More than 150 tests that searched a function's source for a phrase, and so
passed with the behaviour broken, now run the code; converting them found the
restraint, fold-gate, reporter and `fastmdx info` faults above. A ratchet
lists the tests that still read source, each with its reason, and a new one
fails until it is listed. The GUI's browser tests run on CI, on the Ubuntu
3.11 job, and every setting is checked through the page there. The resume
comparison tests hold at any matched thread count. The GPU shakedown script
stops at a failed run and reports every join. The documentation describes the
study block, conversations, attached files and continuation, and tests hold
those claims against the code.

## [2.5.6] — 2026-09-18

A pull and its umbrella windows now come from one configuration, and a
study can be written from a sentence. Those are the two reasons this
release exists. Around them: every refusal given a name a program can act
on, a study designed from a short pilot and priced before it spends
anything, runs that split and rejoin without becoming a different study,
selections given one vocabulary and one documented trap, free energies
given an error bar or withheld with a reason, a box that grows by its own
shape rather than a cube's, and a validation corpus that for the first
time actually runs.

### The thermodynamics analysis could not find the record it needs

`Thermodynamics` looked beside the run for `state_data.csv` and
`production_state.csv`. The simulation phase writes neither. It writes
`simulation/energy.csv`, which six other places in the tree already read --
the dashboard telemetry, the report, the convergence check, the server's
file registry. The two names being searched for exist only inside the
validation corpus, which builds them in a temporary directory as a fixture.

So the analysis raised `FileNotFoundError` on every real run while its tests
passed, because the fixture wrote the filename the code expected rather than
the one the runner produces. `energy.csv` now joins the search order, in the
analysis and in the orchestrator.

*Contributed by Victory0102.*

### Two-dimensional metadynamics reads periodicity from PLUMED

Which biased variables are circular was decided by scanning the PLUMED
script for `TORSION` or `ANGLE` anywhere in the text, then inferring per-axis
periodicity separately for the one- and two-variable cases with the logic
inline in the pipeline. It is now one function, `periodic_dimensions`, which
reads each variable's own action definition and returns a flag per axis.
Reconstructing the bias from hills is likewise now a single N-dimensional
routine that takes per-axis periodicity, rather than separate paths that had
to agree.

This matters for any surface biased on two circular variables, φ and ψ being
the usual pair.

*Contributed by Victory0102.*

### The harmonized benchmark was not harmonized for hydrophobic contacts

**Interaction counts from a harmonized cross-tool run will change.**

`HARMONIZED_PARAMETERS` puts the independent tool on our geometric criteria
so that a disagreement means a disagreement about chemistry rather than about
cutoffs. Its hydrophobic distance read 4.5 A. Ours is 4.0 A -- PLIP's
threshold, and the docstring on our own rule says so in the same breath as
noting that ProLIF uses 4.5. So the one comparison the harmonization exists
to make fair was being made at two different cutoffs, and the gap was
attributed to something other than the cutoff.

The comment directly above that table says to confirm the values against the
pinned test before trusting a harmonized run. Nobody had.

Two further repairs to the same comparison. Molecule healing makes each
molecule whole but does not put the ligand and the protein in the same
periodic image, so the ligand is now reimaged to the protein's minimum-image
copy before the independent tool sees it -- our own distances already use
the minimum image, and the two were not being measured the same way.
And an interaction family the native analysis explicitly *refused* to measure
was being compared as though it had measured zero. A refusal is not a
measurement, and those families are now excluded from the table by name.

The ligand-free negative control no longer manufactures an empty interaction
table. It verifies the ligand's absence from the topology and reports that,
which is the claim the control actually makes.

*Contributed by Tomato_Cultivator (@Paradoxicaly).*

### A phase records what produced it

`fastmdx analyze` run directly against a finished simulation rewrote
`manifest.json` with only the analysis phase, erasing the setup and
simulate records. `self.results` is populated by the `explore` loop and by
nothing else, so a single-phase command reached the manifest writer with an
empty list. The phase result is now recorded before the manifest is
written, and the writer merges what is already on disk: previous records
kept, order preserved, a repeated phase replaced by its latest run,
malformed shapes skipped rather than fatal.

Preserving them raised a second problem. Every other manifest field is
recomputed by whoever writes the file, so a run simulated under 2.5.4 on
the cluster and analysed under a later version on a workstation came back
claiming one version and one machine produced all of it. That is worse than
the gap it replaced: a missing record sends you to look, a confident wrong
one does not.

Each phase now carries `produced_by` -- the version, host and package
environment that produced *that* phase -- stamped where the phase runs.
Phases recorded before this field existed keep no `produced_by` at all,
which is the honest value. Where a manifest holds phases from more than one
version, `versions_seen` and a short note appear at the top level, so a
reader who checks only the header is not told a single version produced the
lot.

*Contributed by Tomato_Cultivator (@Paradoxicaly), with per-phase
provenance added in review.*

### A platform that loads is not a platform that runs

`auto` tries CUDA, then OpenCL, then CPU, and probes each GPU platform
before choosing it. The probe built a Context around a System holding one
particle and no forces, which compiles almost no kernels -- so a platform
whose kernels will not build passed the probe and failed on the real system
a second later.

Found on a workstation whose driver rejected the installed OpenMM build's
PTX. `openmm.testInstallation` reported `CUDA - Error computing forces`
while `auto` selected CUDA, and every run died with
`CUDA_ERROR_UNSUPPORTED_PTX_VERSION` -- with a working OpenCL platform
sitting next in the candidate list, never tried.

The probe now computes a force on two particles with a `NonbondedForce`,
which is what `testInstallation` does and what separates the two outcomes.
A GPU platform that cannot compile its kernels is now skipped, with its
reason logged, and the next candidate is used.

- Tests: 3,191 → 3,218 collected.

### A pull and its umbrella windows come from one configuration

A window whose centre sits beyond a barrier cannot be started from a
bound-state frame. A harmonic restraint holds a system where it already is;
it cannot carry one across a barrier. A window seeded on the wrong side
stays on the wrong side however long it runs, and its histogram describes
the wrong basin while every completion check passes.

The remedy is standard -- pull once, and start each window from the frame
nearest its own centre. Doing that used to mean running a steered
simulation, writing a script to pick frames out of its trajectory, and
assembling the starting structures by hand: three tools and a directory of
intermediate files, outside the configuration and outside the provenance
record.

`steered` may now appear beside `umbrella` in the same study.

```yaml
simulation:
  steered:
    collective_variable: ligand_distance
    ligand_name: BEN
    select_atoms: "resSeq 189 to 195 and name CA"
    to: 2.0
    steps: 5000000
    force_constant: 5000.0
  umbrella:
    collective_variable: ligand_distance
    ligand_name: BEN
    select_atoms: "resSeq 189 to 195 and name CA"
    force_constant: 3000.0
    from: 0.4
    to: 2.0
    n_windows: 30
```

The pull runs first, each window takes the frame nearest its centre as its
starting structure, and the windows then run as an ordinary campaign. The
pull's work is not a free energy and is not reported as one: it depends on
how fast the anchor moved, and its purpose here is starting structures.

Six things that are easy to get wrong, and are now handled:

- **The coordinate is measured under the minimum-image convention.**
  Without it a ligand that crosses a periodic boundary appears to be
  nanometres from its site. In a rhombic dodecahedron the fractional
  reduction alone is not sufficient either; a search over the neighbouring
  cell images is. A pull measured wrongly seeds every window wrongly.
- **The recomputed coordinate is checked against PLUMED's own `COLVAR`.**
  If the selections handed to the seeder are not the ones that were biased,
  the study is refused by name rather than seeded from a coordinate nothing
  drove.
- **A seeding pull records every atom.** `save_selection` leaves water out
  by default; a starting structure is a complete set of positions and a
  subset cannot become one. A pull that will seed windows sets
  `save_selection: all` for itself.
- **Velocities are drawn fresh at temperature.** A pulled frame's velocities
  point along the pull, which is the one direction that would bias the first
  picoseconds of equilibrium sampling.
- **The pull is re-anchored after equilibration**, so it starts from where
  the equilibrated system is rather than from where the input structure was.
- **A seed whose energy is not finite is refused**, with the window and the
  measured coordinate named.

`umbrella.seed_from` reuses a pull that has already finished, so a campaign
that has to be relaunched does not repeat it. `setup_from` reuses a prepared
system from an earlier study: preparation is the human activity and setup is
the first automated phase, so `setup_from` is the name it is given, and it
defaults to the earlier study's output directory rather than to the internal
path beneath it. `prepared_from` continues to work.

`umbrella.from` now defaults to the coordinate measured in the supplied
structure after equilibration, rather than requiring a number the user has
to measure first.

### Selections say which atoms, in one language

Four places ask which atoms -- what an analysis measures, what goes into the
trajectory, what is held still during equilibration, and what a biased
coordinate is measured between -- and they now use one vocabulary.
`select_atoms` names the selection wherever a collective variable takes
exactly one; where it takes two, `select_atoms_a` and `select_atoms_b` say
which is which, and a bare `select_atoms` on a two-group variable is refused
rather than assigned to a group and hoped over. `analysis.select_atoms`
joins `analysis.selection`. The role-specific names -- `site_selection`,
`bilayer_selection`, `axis_selection` -- all still work and say more where
they apply. `ligand_name` and `ligand_resname` are the same key.

Every expression is MDTraj's, and `docs/selections.md` is new: it documents
the four sites, the per-variable table, when a selection is resolved, and
one trap in particular.

**`resid` is not the residue number.** `resid 189` is the 190th residue in
the file, counting from zero; `resSeq 189` is the residue numbered 189. For
a structure numbered from 1 with no gaps they coincide, and for a PDB entry
they generally do not. In trypsin, numbered 16-245 with gaps,
`resid 189 to 195` selects Ile212 through Gly219 while `resSeq 189 to 195`
selects Asp189 through Ser195. Both are real selections, neither is empty,
and nothing downstream can tell which was meant. This project ran a
27-window umbrella campaign on the first of those before noticing.

A biasing block's selections are now resolved against the prepared system
before any window is launched, so an empty selection costs a validation
error rather than a preparation and a failed run.

### A free energy carries an error bar, or says why it cannot

Reported free energies had no uncertainty attached. They now carry one, from
the block-bootstrap over the windows for a PMF and from the reweighted
average for a metadynamics surface -- and where the estimate is known to be a
lower bound rather than an interval, the number is withheld and the reason
named instead of being printed beside a caveat. A figure wrong in a knowable
direction is worse than no figure, because the caveat is read once and the
number is used thereafter.

A metadynamics surface now carries its own convergence band and is labelled
as carrying one.

### The box grows by its own shape, not by a cube's

Padding was applied as though the cell were a cube. A rhombic dodecahedron's
perpendicular widths are not its edge length, so a padding that looked
generous left a solute closer to its periodic image along the short axis
than the requested clearance -- which matters most for exactly the runs that
pull a ligand away from a protein, since the pulling direction is the one
that has to stay clear.

The requested clearance is now measured in the box that will actually be
built. Relatedly, nine quantities that need the unit cell now consult it;
three did before.

### Preparation is a result, and it is cached

A preparation that fails is a result and is now recorded as one, so a
campaign that retries does not repeat a failure it has already paid for. The
complex is repaired once per structure rather than once per ligand copy,
which is what made two structures look hung when they were working: 900
seconds of real work, now reported as such.

### Metadynamics reads its own stored heights

The stored hill heights are already tempered, and were being tempered a
second time on readback. The bias is now looked up rather than resummed from
every hill.

### Interface parity is a test, not a promise

The claim that graphical controls, command-line flags and Python options are
generated from one set of declarations is now asserted by 53 tests across 12
contracts, rather than maintained as documentation.

### The validation corpus can run the corpus

The corpus job installed with pip and the corpus needs conda, so the job had
been passing without running anything it was written to run. It now runs, on
a machine with somewhere to run it, and the end-to-end seeding test runs
there too -- the path that opens trajectories and builds OpenMM contexts,
which no other test reached and where both of the seeding bugs above lived.

Also: `fastmdx info` is the command, not `fastmdx doctor`; a corpus test that
asserted the installer now asserts the capability; and tests that shell out
to a tool declare it.

### A study can be written from a sentence

`propose_config` has always taken a callable -- prompt in, text out -- which
is a reasonable thing to ask of a developer and an unreasonable thing to ask
of somebody who wants to run a simulation. `fastmdx agent` is that callable,
built from a choice made once.

```
fastmdx agent "trypsin with benzamidine, 100 ns, umbrella along the
               unbinding coordinate" -o study.yml
```

Two providers by name and a third taking any OpenAI-compatible base URL,
which covers DeepSeek, vLLM, Ollama, OpenRouter and most local servers. They
speak the same shape, so there is nothing to add per vendor: a list of
vendors goes stale and a protocol does not.

What the Agent writes goes through the same `validate_config`, by the same
code, with the same refusals, as a config typed by hand. When the validator
refuses, the refusal goes back and the Agent repairs; `--attempts` bounds
that loop and defaults to 3 on measured evidence rather than on a guess. The
repair attempts print as they happen, because they are the only visible sign
that anything checked the config.

The key lives in one file outside any study, owner-only, and the environment
is read first so a cluster job or a CI run never has to store one. It never
enters a config, a manifest, a log line or an error message. `agent_model`
records which model wrote a study, because "why did this pick 300 K" has a
different answer depending on whether a frontier model or a 7B on a laptop
proposed it, and an alias is not a version.

`agent/evaluate.py` and `scripts/measure_nli.py` measure the interface
rather than assume it. Two quantities, and the second is the point: *valid*
is cycles to a config the validator accepts, *correct* is whether it meant
what was asked. A config can validate and be the wrong study -- 300 K where
the sentence said 310, a setting simply omitted, or a concentration written
in millimolar where the field is molar. The evaluation set is fourteen
sentences across easy, medium and hard.

### The Agent in the browser is a conversation with the run in front of it

`fastmdx agent` with no request opens the same server `fastmdx gui` starts,
landing on `#agent`. One browser, one codebase; two commands that started two
servers would be two things to learn for one thing to use.

The panel is a conversation that can see the config, the run and the
results. It edits rather than restarts, answers questions about what is on
screen, and when told to, runs, stops with a confirmation, and opens pages.
It never acts unasked. Every field of a config it writes reaches the run
through one renderer, so what the thread shows is what launches.

The key is typed in the browser, sent once, and stored server-side, because
a browser cannot hold a secret: anything the page keeps is readable by
anything else the page runs. It is never sent back, and a test asserts the
response contains no key at all -- a page that never receives one cannot
leak one. `unvalidated` is refused at this door with the same code the CLI
gives, because a mode that existed in one door and not the other would be
two pieces of software wearing one name.

### A short pilot says what an umbrella study should be

An umbrella study's window spacing and force constant decide whether it
produces a free energy or a refusal, and neither can be read off the
structure. Finding them has meant running a study, watching it refuse,
changing something and running it again.

Every window already carries the number that fixes both. It comes to rest
where its restraint's pull matches the free energy's, so its displacement
times its force constant is the gradient of the surface there -- the one
place an umbrella study reports the slope directly. Read a handful of
windows that way, run briefly, and they measure the gradient along the whole
coordinate.

`design_from_a_pilot` solves the two requirements together. A window has to
stay within half the distance to its neighbour, which bounds the constant
from below; neighbours have to overlap, `d <= 2.5 sigma`, which bounds it
from above. Asking a window to use four fifths of the room it is allowed
gives `d = 2.5 kT / G` and `k = G^2 / kT`. On the trypsin-benzamidine
coordinate a stretch measuring 223 kJ/mol/nm gives 0.0344 nm at 12,970
kJ/mol/nm^2, against the 0.0344 nm at 13,000 that study reached by hand over
two days and three attempts.

The design checks itself before it runs. `predicted` says where every window
it proposes would come to rest, how much of its allowance that uses, and the
area it would share with its neighbour, computed from the distributions the
restraints imply rather than asserted. `measured_over` says where the
readings stop. A proposed study can be refused, repaired and proposed again
without leaving the planner.

### A study is priced between setup and the part that costs something

`--autonomous` now runs, in two stages with an estimate between them. Cost
scales with the solvated particle count, which depends on box shape, padding
and ion concentration -- decisions setup makes. A protein of 2,000 atoms is
60,000 solvated, so guessing from the residue count would be inventing the
water, which is most of the atoms. Setup settles the count, the estimate
comes from that count on this machine, and the simulation starts only if it
fits the budget.

The gate sits where the information first exists and before the cost is
incurred: earlier it would be guessing, later there would be nothing left to
stop. Refusing keeps setup's output, so a shorter study reuses it through
`setup_from`, and the refusal names both figures -- the estimate and the
budget -- because the answer to "too expensive" is usually a shorter run
rather than a larger allowance, and a caller cannot make that choice without
the numbers.

`--autonomous` refuses without `--budget-hours` rather than defaulting. A
default allowance would be a number nobody chose deciding how much of
somebody's card to spend.

### A cone on the angle, and the room it took out of the bulk added back

A window on a distance holds the ligand at a radius and leaves it free on
the sphere of that radius. The bulk reference the recombination uses,
`-2kT ln r`, says only that the room at radius r is `4 pi r^2`.

Two things have to be true for that to mean anything, and on a real site
neither was. A study of trypsin and benzamidine measured both: the sphere 1
nm from its S1 site is 12 per cent outside the protein and 50 per cent at 2
nm, because the coordinate's origin is a centroid of backbone atoms and is
buried. And one window's ligand visited between a twentieth and a third of
what was open to it, because a sphere of radius 2 nm has 50 square
nanometres of surface.

`cone` answers both at once: a flat-bottomed wall on the angle between the
site-to-ligand line and an axis fixed in the protein, confining the ligand
to a cap of solid angle `Omega = 2 pi (1 - cos theta)`. Flat-bottomed rather
than harmonic, so inside the cone there is no bias at all. The axis is the
direction from a named group's centre to the site, so it turns with the
molecule instead of pointing at a corner of the box. The cone is measured
off the pull rather than chosen, and each window starts inside the wall it
will run under.

The solid angle is integrated rather than assumed. A wall is a quadratic
penalty, not a cliff: at 5,000 kJ/mol/rad^2 the ligand reaches about three
degrees past thirty, which is seven per cent more cap, and that number
enters a binding free energy as a logarithm. `solid_angle` integrates the
wall's own Boltzmann factor over the sphere.

Running inside a cone changes one side of the binding free energy and not
the other: the bulk state gives up `4 pi / Omega` of its room and a bound
pose that fits inside the cone gives up none. `binding_free_energy` takes
the cone the windows ran under and adds `kT ln(4 pi / Omega)` back. Both
numbers are reported -- `delta_g_before_the_cone_kjmol` is what the curve
says and `delta_g_kjmol` is what it means -- because a reader checking the
arithmetic should see the step rather than the result of it.

The half of that derivation which can fail is the bound state, so it is
measured. Every window writes the wall's own bias beside its coordinate;
`wall_bias_where_the_bound_state_is` reads that column out of the windows
holding the bound state, discards what the study discards, and takes the
worst rather than the average -- one window pressed against the wall is
enough to have taken population out of the integral. Above a tenth of RT the
binding free energy is refused, with the number and the remedy. Where no
window recorded the column, the result says the check was not made rather
than reporting a zero that would read as a wall that stayed quiet.

The plan's `cone` block records what the correction will cost before it is
spent, and the windows' own records are read from the directory the runner
writes them to.

### Every refusal says which refusal it is

437 sites in this package raise, and every one of them now carries a code: a
stable name a program can act on rather than a sentence only a person can
read. `MissingPathError` is a path the user gave that is not there;
`MissingResultError` is an analysis looking for a phase that did not run.
Both were `FileNotFoundError` and indistinguishable, so a caller could only
guess -- and guessing wrong means editing a correct config, or re-running a
phase that was never the problem. `OutputExistsError` refuses to write over
a finished study, because the cost of being wrong is asymmetric: refusing
costs one argument, overwriting costs whatever the run took. Where a class
replaces a builtin it must still be an instance of it, and a test holds that
-- widening never breaks a handler, narrowing silently does, and only in the
path nobody exercises until it matters.

The disclosure rule -- what may be told to an automated caller -- is
enforced by the registry rather than at each raise site, so a semantic
refusal cannot leak a set of permitted values by accident.

Not enough data is a refusal too, and it says how much short.
`summarise()` has always withheld a mean it could not stand behind; the
withholding was prose, so nothing could tell "three frames here" from "the
correlation time is not resolved, run longer". Three conditions are now
separated -- `analysis.sampling.too_few_frames`,
`analysis.sampling.correlation_unresolved`,
`analysis.sampling.too_few_independent` -- and `sampling_shortfall()`
answers the question the refusal leaves open. The reason is a `str` subclass
carrying its code, so it prints, formats and compares exactly as the plain
string did and the report layer is untouched.

A new raise site that says nothing about itself now fails the suite. The
assertion is the property rather than a fraction of it: a floor of 0.99 let
through exactly what it was meant to prevent.

### Drift is told from scatter

Pooling combines estimates of one quantity. If the segments are not
measuring one quantity -- a system still moving across the whole run -- the
pooled mean is a confident number for a quantity that does not exist.

Segment means that disagree in no order say the per-segment errors are too
small: the mean stands and its error is a lower bound. Segment means that
climb or fall say the system had not settled at the scale of the whole run:
no mean, `analysis.sampling.drifting`, and the remedy is a longer run rather
than more pooling.

The ordering is tested by permuting the segments rather than by assuming a
distribution. The statistic is the weighted least-squares slope against
segment index and the null is that slope with the same means in random
order -- exact for any number of segments, which matters because a run is
often three or four and a t approximation on three points is a number rather
than a test. Heterogeneity is reported as Cochran's Q over its degrees of
freedom rather than as a p-value: a ratio of three is plainly too much and
needs no distribution to say so. Both conditions are required before calling
drift, because an ordering of segments that agree is a trend of nothing, and
on the p-value alone a settled eight-segment run would refuse one time in
twenty.

A study that passes still says what its windows did, and a window's remedy
is sized against the gate it actually broke.

### A study may be split, and says when it may not

A checkpoint restores positions and velocities. It does not restore the
biasing state, and for two methods that is the whole calculation. So the
first thing built here was the refusal.

Metadynamics split into segments begins the second piece from zero bias with
the system in a well the first piece already filled. The surface that comes
out is wrong and does not look wrong -- it is smooth, it plots, and the
depth is off. A steered pull is worse: the restraint is placed by absolute
step number, so a resumed piece pulls from an anchor the protein is not at,
and the work integral is taken along a path nothing walked. A hand-written
PLUMED script refuses too, because what state it keeps is not something this
software can read. Two are safe and say so: an unbiased run carries nothing
beyond positions and velocities, and an umbrella window's restraint is a
function of the collective variable and not of time. `Queue.submit` consults
this before the first segment's hours are spent.

The resume path is now run rather than read. Twenty argon atoms, a real
`System`, a real checkpoint: a resumed run reproduces the run it continued
to 1e-6, and a checkpoint from a different system is rejected with OpenMM's
own reason travelling out in the refusal -- "wrong number of particles"
sends somebody to the system they built, "could not be loaded" sends them to
the disk.

The third claim did not hold. A truncated checkpoint loads silently: at half
length it loads and gives the right positions, at a tenth it loads and gives
wrong ones, and at no point does OpenMM object. There is no length or
checksum in the format. So a finished run seals its checkpoint -- size and
digest, written beside it on completion -- which detects truncation and,
because it is written on completion rather than by the reporter, means the
segment reached the end. A run killed partway leaves a checkpoint and no
seal, and the next segment refuses.

A segment must run the same study, not a cheaper one. `plan_segments` zeroed
`npt_steps` after the first segment to skip equilibration; the runner gates
the barostat on `npt_steps > 0`, so zeroing it removed the barostat from
production. Segment 0 ran NPT and the rest ran NVT -- two ensembles in one
trajectory, joined and analysed as one, with nothing downstream able to tell.
A resumed segment now keeps one token NPT step where the study wants a
barostat and zero where it does not.

A joined run is read as joined, because reading it as one loses the joins.
The report finds the joins itself and stops when they say stop. What a join
costs is measured rather than assumed: the barostat's adaptive move size is
not in the checkpoint, and the magnitude at production size is what decides
whether that is a footnote or a rule about minimum segment length.

### The machine measures itself, and learns from what it has run

`measure_this_machine()` is a bootstrap: argon, no water, no PME, no
constraints. A machine that has run real studies knows more about itself
than that.

Every finished run now writes `cost.json` beside its output -- particles,
steps, seconds, platform, precision. The clock starts after the system is
built and before the first step, so it times integration rather than setup,
which does not scale with step count and would overstate short runs badly. A
resumed segment records its own steps. `calibrate_from_runs` fits across
them, on real system sizes, real force fields, PME rather than a plain
cutoff.

The part worth having is not the better constant. It is that a fit can say
something a single point cannot: whether the model holds here at all.
Seconds are taken to go as particles times steps, and a `fit.spread` past 3
refuses rather than averaging through a disagreement that wide. A queue's
budget is arithmetic over those numbers, and a study says how long it will
take on this machine and holds the line to it.

### Four measurements per frame

A coordination number, a residue-pair distance, a moment of inertia and an
end-to-end distance for an unstructured chain. None needed a new phase; each
is one number per frame and each goes in beside `rg`.

`coordination_number` counts one selection within a shell of another. The
cutoff *is* the measurement -- water round Mg2+ is six at 0.28 nm and eleven
at 0.35 -- so no number is assumed. The default reads the first minimum of
this run's own g(r), records that it did, and refuses where the curve has no
shell in it. Finding that minimum needed the scatter of g(r) taken at the
peak's own radius rather than in the bulk: counting noise grows as 1/r, so
measured against the bulk figure a structureless liquid reports a hydration
shell. On randomly placed points the scatter was 0.569 inside 0.3 nm against
0.071 beyond 1.5, a ratio of 8.0 against the 1/r prediction of 7.8.

`pair_distance` separates two selections by centre of mass or closest
approach, `end_to_end` measures a chain's extension, and `moments_of_inertia`
gives the three principal moments, which separate a rod from a disc where the
radius of gyration cannot. Three of the four carry a periodic hazard and say
so rather than leaving it in the curve: minimum image returns the shorter way
round, so a separation past half the box is reported as an approach and the
line folds back with nothing to show that it has.

`requires_naming` is new, and is why two of these are absent from the
automatic plan: every other analysis takes its subject from the structure,
and these take it from the user.

### A number the quantity cannot be is refused

pH 25, a negative duration and a temperature below absolute zero all
validated until now, and so did 150 in a field that means molar -- the
thousandfold slip the evaluation set exists to trap. Twelve settings gain
bounds where the bound is a fact rather than a preference. A 10 fs timestep
gets none, because it is unstable and not impossible.

### What nothing checked says so

A figure drawn by a phase that worked outside the schema carries a visible
`unvalidated` mark. Only the unchecked phases: a trajectory from a validated
simulation is sound even when the analysis over it was not, and a mark on
everything stops being read. No setting removes it; the way out is to rerun
inside the schema.

### Figures in colour, greyscale, or both

`analysis.figure_colours` takes `colour`, `greyscale` or `both`, declared
once as a schema field with `choices`, which is what generates
`--analyze-figure-colours`, the GUI control and the config validation.
`colour` uses the Okabe-Ito palette, chosen to stay distinguishable under
the common forms of colour vision deficiency; `greyscale` drops hue and
carries the same distinctions in value and hatching, which is what a print
journal wants; `both` writes the colour figure as `<name>.png` and a
greyscale copy as `<name>_greyscale.png` beside it, so the choice does not
have to be made before the journal has been. The primary keeps its name
whichever mode drew it, so the report, the dashboard and every reader that
knows about `figure_path` are unaffected. British and American spellings are
both accepted.

A figure now says what it shows, in one house style: what the number means,
the legend inside the axes, and which frames its mean came from. A time axis
is the run's clock, the frame number, or nothing.

### Equilibrated and converged, in the field's own words

"Settled" was this package's word for two different physical ideas, and it is
not the field's word for either. `statistics.py` cites Chodera's automated
equilibration detection and its function is called `detect_equilibration`,
while the class it returned was called `Settled` and about ninety
user-facing strings said "settled" -- on every figure, in every report.

An observable that stops drifting has **equilibrated**; that is Chodera's
own word, and the transient it discards is the equilibration period. A
metadynamics bias or a free-energy surface that stops changing has
**converged**. They are different claims. An independent sample is a whole
one, and the frames that are thrown away have one noun.

### The GUI is one frame

Three columns: the study in the sidebar, the work in the middle, a log-and-
files panel beside every page. Each column scrolls alone and the wordmark
stays put. One nav, in the order somebody works, with the citation in sight.
The builder asks four questions and the phases are tiles. The Report page
reads the report where the study ran, and works on a base install. The
Overview holds what the sidebar cannot. The structure sits above the charts,
the summary cards are two across, and their text wraps.

### The documentation is a set, not a pile of pages

The pages were individually well written and were not a documentation set.
Two of the six components had no page at all, one page held seven unrelated
subjects, and eleven claims described behaviour the code does not have.

The structure is now the six components in the order a study moves through
them: a Config specifies the study, four phases run it, a Manifest records
the result, and four interfaces write a Config -- the GUI, the CLI, the API,
and the Agent in place of a person.

Six new pages. `agent.md` leads with the claim the design turns on: what the
Agent writes goes through the same validator, by the same code, with the
same refusals, as a Config typed by hand. `manifest.md`, because
`manifest.json` was a table row in `results.md` and is half of what the
software is for. `config_reference.md` lists all 119 settings in the groups
the GUI form and `--help` already use. `analyses.md` is the per-analysis
catalogue, `developers.md` takes the contributor material that was loose in
user pages, and `validation.md` covers the corpus, cross-tool and environment
measurements.

`refusals.md` goes from 1,113 lines to 266 and covers refusals; its other six
subjects went where they belong. Renames: `cli_reference` to `cli`,
`configuration` to `config`, `getting_started` to `first_study`, `phases` to
`how_it_works`, `simulations` to `studies`, `usage_examples` to `examples`,
`remote` to `clusters`. Every correction is traced to source, and the numbers
in the pages are held by tests so they cannot quietly decay.

### Eight defects, and what finding them turned up

The resolved config named only what was typed. It now names every setting
every phase used -- per phase, exactly the dictionary the phase was handed,
not a reconstruction of it. A study that decided two settings wrote two; it
writes 108.

A study-level `agent:` never reached the manifest. `unvalidated` stamped no
figures. The Agent panel's "Load into the form" did nothing, and two GUI
sections collected settings and dropped them.

Then, from asking what a complete resolved config changes for its readers:
`cross_tool` took the ligand from a field that has a default, so every apo
protein's config would have claimed one and the comparison would have hunted
a residue that was never prepared. `join_segments` refuses to concatenate
segments from two studies and could not -- it read a path no run writes, so
every digest came back empty and three segments at two different pH values
joined without complaint. The CLI and script renderers turned a resolved
config into 108 settings, one of them a ligand for a protein without one.
And the GUI offered "autonomous -- draft it and run it" and drafted.

Two readers of one path, again, in two more places: an umbrella window's own
record was written under `simulation/` and looked for one directory up, and
a run's own answers were worked out and then thrown away.

The same-solvation guard read its evidence backwards. A segment after the
first runs with `include: ["simulation"]` and `setup_from` pointing at
segment 0, so it never runs setup and has no `setup_parameters.json` of its
own -- and the absence of that file is the evidence the two share a
solvation, not that they do not. The guard now refuses only when both counts
are known and differ, and says the two numbers when it does.

About twenty settings remain deferred decisions written as `null`, and those
follow whichever version replays them. The docs say so.

### Housekeeping

A `.mailmap` collapses nine committer identities on `main` to one. Log
capture takes the logger that emits, not the root. Water is not a ligand.
Two claims about the literature that could not be sourced are removed. The
V4 threshold is fixed before the result it judges exists. Tests that do not
check an error bar no longer pay to compute one. Windows paths are compared
as paths rather than as strings.

Read the Docs served `FastMDXplora 0.1.1.dev50+g52cfb8616` in the title of
every page while PyPI and conda-forge both carried 2.5.5: the build clones
shallow and without tags, so setuptools-scm found no tag to resolve against
and stamped its guess into every page. `post_checkout` now fetches the tags
and deepens the clone -- both are needed, since the version is the nearest
tag and the distance to it is counted in commits a shallow clone does not
have. The fallback changes from `0.1.0` to `0.0.0+unknown-version`, because
a number shaped exactly like a release made a build that failed to find its
version indistinguishable from one that found it.

The conda environment file installs what it says it installs. PLIP was cited
and not run, and the docs said otherwise. The seeder reads the spelling the
docs lead with. The README's link row is Quick start, Agent, Cite; the
conda-downloads and engine badges are gone. The software says what it is
rather than what its name stands for. Equilibration steps are not simulation
steps. Several windows can share one GPU, and this said they could not. A
window can be held at its own force constant, and one that could not be held
says what would have held it. Production resets the clock, so a held
window's COLVAR had two of them; COLVAR is production and the settling has
its own file. The recombination ran out of iterations before it ran out of
progress. A slope through two bins is not the slope of either. A study that
names a prepared system does not prepare another one. The shakedown refuses
an occupied output directory before measuring the machine rather than three
minutes in. A test that passes because the network is down is not a test, and
a hangup is not an incident.

## [2.5.5] — 2026-08-22

A correctness fix and eight repairs to what the software says while it
works. Ligand pose RMSD was wrong for any ligand that left the pocket;
everything else here is a message, a refusal, or a test that was not
measuring what it claimed.

### If you have quoted a ligand RMSD for an unbinding run, recompute

**Nothing followed the ligand across the periodic boundary.** The analysis
took raw Cartesian displacement after protein alignment, and `superposed`
discards the unit cell, so a ligand crossing a face jumped by a box repeat.
On the 20 ns T4-lysozyme unbound control the benzene gave 65 frame-to-frame
jumps above 2 nm, the largest clustered at 6.58-6.80 nm between frames 10 ps
apart, and the reported RMSD reached 9.49 nm in a box smaller than that. A
benzene does not travel 6.8 nm in 10 ps.

A bound ligand never crosses a face, so bound-state results are unchanged --
a regression test pins that. The affected quantity is the unbinding or
free-ligand case, where the reported path was the box rather than the
ligand.

The displacement is now unwrapped: each frame takes the image nearest its
*predecessor*, not the one nearest the receptor. Consecutive frames are a
saving interval apart, so a step of nearly a whole lattice vector is an
image swap and nothing else, which is what makes rounding exact here.

Two earlier attempts imaged per frame into the receptor's cell and are
recorded in the tests so the approach is not tried a fourth time. The first
rounded fractional coordinates, which is correct only in a near-orthogonal
cell; in the rhombic dodecahedron these runs use it picks a longer image
than the true minimum for 29% of random pairs, and it moved the control's
maximum from 9.49 nm to 9.22 nm. The second delegated the minimum image to
MDTraj, which handles triclinic correctly, and made the jumps worse --
59 to 84. Per-frame imaging answers "where is it now" and cannot make a
path continuous.

**The fix was also rejected twice on magnitudes that were asserted rather
than computed**, and the run's own data acquitted it. "A step above 0.3 nm
is not physical motion" presumed a diffusion coefficient near 0.1 nm²/ns.
The unwrapped series implies 1.60 nm²/ns from its own rms step -- where
benzene in TIP3P belongs, TIP3P over-diffusing by roughly twice -- and at
that value the series is Gaussian to counting noise: 188 steps above 0.3 nm
observed against 187 predicted, 14 above 0.5 nm against 10, a largest step
of 0.664 nm against an expected extreme of 0.698 for 1,999 draws, and none
at all above 1 nm where the wrapped series had 72.

### A refusal now reaches the person who can act on it

Three analyses refused correctly and said so only in the debug log.

`rdf` could not succeed on a default configuration at all: its default
pair is the solute against water oxygens, and a default run saves the
solute alone, so two defaults contradicted each other. It is now absent
from a default plan rather than failing in it -- `_build_plan` already
skipped analyses declaring `requires_water`, and `rdf` had simply never
declared it. An explicit `include: [rdf]` still runs it, and where the
trajectory holds no solvent the refusal names `save_selection: all`.

More generally, an analysis that refuses now prints its reason beneath its
row in the results table. The message was already carried on the result;
the row renderer had no parameter for it. A bare exception class name is
suppressed rather than printed, since it occupies the line an explanation
should hold.

And it is now said once. An analysis that raised also printed
``✗ ERROR Analysis 'rdf' failed`` several analyses before the table was
drawn -- a line that named no reason, in a place where nothing could yet
be done about it. It is suppressed on the console rather than demoted:
`fastmdxplora.log` still records it at ERROR with its traceback, because a
log that filed it at DEBUG would describe a run as clean when an analysis
failed in it. The console and the audit record want different things.

### Findings that were not findings

`rdf` reported a first peak from a flat curve. On a 0.1 ns Trp-cage run
g(r) spanned 0.000 to 1.074 and peaked at 1.782 nm -- the last bin before
half the box -- recorded as a hydration shell at 1.78 nm with no
qualification. Two criteria now separate a peak from the tallest bin of
noise, both read off the curve rather than set as thresholds: it must be a
local maximum away from the edge of the measurable range, and it must stand
above the bulk by more than the bulk's own scatter. Where neither holds the
finding says `not_a_measurement`, as the radius of gyration already did.

### Messages that described the wrong run

`--help` raised on every subcommand carrying a literal percent: `71% of a
cube` in `box_shape` was read as a format specification. The doubling now
happens at render, not in the schema, because `config/generate.py` and the
GUI print the same text verbatim and the interface-parity test requires
them to match byte for byte.

A ligand supplied by hand -- the offline route, where there is no network
and the SDF is handed over directly -- was reported as removed one line
before it was loaded and placed. And `analyze` printed a SIMULATION banner.

### A campaign says how far along it is

A member of a campaign has no terminal, so a three-member study printed
`0/3 done` for hours with no way to distinguish a healthy run from a
stalled one; the only recourse was watching a DCD grow. Nothing new is
recorded: `live_status.json` already carries `current_step` against
`total_planned_steps`, and the study's heartbeat now reads it back. Where
it cannot be read the heartbeat says less rather than failing.

### The restraint test asks a question its data can answer

Five versions of `test_restrained_atoms_move_less` have failed, each
replaced on a reading of the previous failure. The reading was wrong every
time, and the same wrongness underlies all five: the test asserted a
*trend* -- that the free arm climbs away and the restrained arm does not --
using a statistic built from two numbers.

`setRandomNumberSeed(7)` made that look safe and does not. OpenMM's CPU
platform sums forces in thread order, so the trajectory depends on the
thread count as much as on the seed. On one machine, one seed, unchanged
source: the free arm's final displacement is 0.224 nm at one thread and
0.520 nm at eight. Across three observations it spans 0.140, 0.224 and
0.520 nm -- a factor of 3.7 -- while the restrained arm sits at 0.035 and
0.036 nm over the same range. Two thread counts failed two *different*
assertions, which is what a wide distribution does to a statistic drawn
from two of its samples.

What a positional restraint controls is amplitude, so that is what the
test now asserts: every restrained block below every free block, first
block discarded on both arms. Replayed against all three observed
trajectories it passes with the distributions separated by 3.0, 3.4 and
4.1 times, where the old assertions failed two of the three. The thread
count is deliberately not pinned -- a test that passes only at a
particular thread count measures the platform rather than the physics.

### Python 3.14 is not supported, and this says why

`requires-python` remains `>=3.9, <3.14`. The ceiling was moved to 3.14 and
moved back within the hour, and the reason is worth publishing so nobody
repeats the check that missed it.

Every distribution in the dependency set publishes cp314 wheels, which was
verified first and was the wrong question. PROPKA is pure Python: it
installs anywhere and runs where its code runs. On 3.14 it raises
``'Parameters' object has no attribute '__annotations__'`` --
`propka/parameters.py` reads `self.__annotations__`, an instance lookup
that resolved to the class dict through 3.13 and does not under PEP 649,
where class annotations are computed lazily through `__annotate__`. The
current release is 3.5.1, it declares `>=3.8` with no upper bound, and no
fix has been published.

The full suite is otherwise green on 3.14: 3,171 passed, two failed, both
from that one call. PROPKA is a run dependency of the conda package, so
`requires-python` cannot claim 3.14 while pKa assignment raises there. The
bound moves when PROPKA ships a release that runs on it.

A related correction: the `publish.yml` version gate told a failing release
to bump `shim-package/pyproject.toml`, which has taken its version from the
tag through setuptools-scm since 2.5.4. It now names the causes that can
actually produce the mismatch.

### The 3D viewer keeps water, ions and the cell during playback

*Contributed by Tomato_Cultivator (@Paradoxicaly).*

Trajectory playback streams the solute-only trajectory, which is what the
run saves. Water, ions and the periodic cell live in the full solvated
topology, so switching a viewer into playback -- or changing which run it
showed -- dropped them, and the toggles for them went on claiming they were
on. The full topology is now mounted as a static environment overlay
alongside the played frames, aligned to them, with the toggle states
reasserted on every run change and a viewer generation counter so a slow
load for an abandoned run cannot repaint the current one. Where the
environment cannot be fetched the viewer says so rather than silently
showing less.

Two rendering changes come with it, both about a solvated box being mostly
solvent. Water is drawn as oxygen markers rather than every bond, since
rendering thousands of water hydrogens hides the solute the person is
looking at; the Hydrogens control still exposes the atom-level view. And
the periodic cell, which is physically larger than the protein, is drawn
thinner and at an opacity that depends on whether water is shown, so the
guide stays visible without overpowering a protein-only view.

On the server side, a run whose process exits non-zero now reports the
failure with the relevant line from its log rather than a bare return code,
and telemetry that predates the current process is recognised as stale
rather than shown as if it were live.

### Tests

A deposited `.dat` now names its own layout. The two conventions under one
extension -- comma-separated with a header, whitespace with none -- have
been recorded in `options.json` since 2.5.4, which serves a reader who
knows to look and still has the run directory. The whitespace form now
carries a `#` line saying how to read it, because a deposited file
outlives its directory. `np.loadtxt` skips such lines by default, so
nothing that reads these files changes.

Almost nothing. The cross-tool harness reads one of these back, and it took
its delimiter from the file's first line -- which is now that note, and the
note contains a comma. A whitespace file was split on commas, the column
names came back wider than the array, and the lookup raised `IndexError`.
It read correctly for `ligand_rmsd`, whose preferred column name happened
to match the first comma-split token, and failed for `sasa`. The delimiter
now comes from a data row instead, which also repairs a PLUMED
`#! FIELDS` header that the old path mis-parsed in 2.5.4.

A sweep whose runs share one system and one setup block is told, at plan
time, that its members will each solvate independently unless
`simulation.prepared_from` is set. Solvation does not place water the same
way twice: a three-member seed sweep gave 30,654 atoms against 30,803, so
anything called a replica sweep measured dynamics variance plus solvation
variance, and no recorded setting showed it. This names the setting rather
than changing the default, because sharing setup silently would make a
study half-run under the old behaviour incomparable with its own earlier
members.

Two tests written for this release listened to a logger that does not
exist. Both named `fastmdxplora.…`; the package logger is `fastmdx`. Both
also captured through the root, while `setup_console` sets
`propagate = False` on the package logger -- so a record need not reach
root at all. One failed on every Python 3.9 job; the other passed
throughout, asserting against a logger it had never configured. They now
attach to the logger under test.

The boundary fix arrived with seven tests that all exercised the helper
directly and none through the analysis. Mutation showed the cost: replacing
the call site in `compute` with `followed = None` -- routing straight back
to the pre-fix branch -- left the entire suite green. A helper can be
proven and unused. `test_the_analysis_actually_uses_it` closes it, and is
checked by that same mutation.

- Tests: 3,119 → 3,191 collected.


## [2.5.4] — 2026-08-17

A correctness fix. Interaction counts from any run that computed more than
one analysis were too high.

### If you have published interaction counts, recount

**One analysis was disturbing another.** MDTraj's `superpose` rotates
coordinates in place and returns the same object, and the analysis layer
handed every measure the same trajectory. A measure that aligned -- RMSF,
ligand RMSD, clustering, dimensionality reduction, order parameters,
B-factor comparison -- left every measure after it reading rotated
coordinates. What a measure reported depended on which other measures had
run before it, and nothing in the record could show it, because "which
other analyses ran" is not a setting.

Compounding it: rotation does not rotate the unit cell. Minimum-image
distances taken afterwards map atoms through a box that no longer
describes the frame, which does not fail. It answers, wrongly.

On a 20 ns trypsin--benzamidine run, `pl_interactions` reported 252
hydrophobic contacts when it ran after three aligning analyses and 10 when
it ran alone, on the same trajectory in the same container on the same
day. The same ligand--protein pair measured 1.64 nm before alignment and
1.83 nm after. **The smaller count is the correct one**: contacts counted
after superposition are counted through a box that does not match the
coordinates.

Any interaction table from a full pipeline run, or from any `analyze` that
included an aligning measure, over-reports. Re-run the analysis on this
release; the trajectories are unaffected.

Each analysis now receives its own copy of the trajectory, and every
superposition goes through a helper that aligns a copy and drops the box
that no longer describes it. A test asserts that a measure gives the same
answer alone as in company.

One existing test had accommodated the defect rather than catching it: it
compared its result against the caller's trajectory and passed only
because superposition had mutated it, with a comment explaining the
mutation as though it were behaviour.

### Provenance

The environment record consults distribution metadata where a module
carries no version attribute, so PDBFixer -- which decides every
protonation state in a run -- is named rather than reported as merely
loaded.

A ligand whose chemistry was inferred from coordinates now leaves that
chemistry in `setup/ligands/`, where the next analysis finds it instead of
inferring again. Chemistry read from a file was already on disk; the
inferred kind, which is the weaker of the two and the one this software
labels a guess, was the only kind leaving no record of what was guessed.


## [2.5.3] — 2026-08-16

Measurements the software can be checked against, and four numbers that
change.

### Read this before upgrading

**The fraction of native contacts is a different number.** Q's contact set
S is now over pairs of heavy atoms, which is the definition Best, Hummer
and Eaton published and the one MDTraj's reference implementation uses.
It was over residue pairs, taking one closest-heavy distance for each,
which is a coarser measure and not comparable with a Q quoted anywhere
else. On a peeling hairpin the two readings stand 0.263 apart on a scale
that runs zero to one. Any Q recorded before this release is the residue
reading; `scheme: residue-closest-heavy` still produces it, named so that
choosing it is deliberate. The defect survived because the test asserting
the published formula compared against a restatement of the
implementation's own choice: the code and its test agreed with each other
and neither agreed with the paper.

**A stated ligand charge is now a check rather than an override.** Where
`ligand_net_charge` disagrees with the formal charges in the chemistry
file, setup stops instead of warning and proceeding. The file is what gets
parameterised, so a configuration claiming +1 over a neutral amidine
produced a run whose charge record and whose chemistry disagreed. An
existing study that carried a mismatched charge will now refuse; the fix
is a file in the protonation state the study means, which for an amidine
or a carboxylate at physiological pH is not the Chemical Component
Dictionary's ideal form.

**Trajectories hold the solute.** `simulation.save_selection` defaults to
`not water`, taking a 20 ns run of a small protein from about 740 MB to
under 80. The topology that matches what was written is saved beside it as
`trajectory_topology.pdb`, and every reader prefers it. Anything outside
this software that loads `production.dcd` against the prepared system's
topology will now fail on an atom-count mismatch: load the file beside the
trajectory, or set `save_selection: all`. The water-site analysis needs
`all` and says so rather than reporting an empty result.

**Solvent-accessible surface area is of the protein.** Computed over the
whole box it was occluded by the very water whose access it measures,
which made it both wrong and slow.

### Measured against something outside the trajectory

Backbone N--H order parameters, in the Lipari--Szabo sense, for comparison
against NMR relaxation. Per-residue fluctuations against a deposited
structure's B-factors, reported as a correlation and not as an accuracy,
because a refined B carries static disorder and the lattice damps the loop
motion a solution trajectory is free to make. Density, energies and
temperature read back from the state record the simulation already wrote,
with density reported only from a constant-pressure run. The radial
distribution between two selections, stopped at half the smallest box
dimension, past which the minimum-image convention supplies only part of
each shell and the curve falls away for a reason belonging to the box.

Standard-state binding free energy from a one-dimensional potential of
mean force, refused where the run never reached bulk: beyond the
interaction the curve must fall as -2kT ln r, and windows that stopped
while the ligand was still held give a smooth curve and a plausible number
that is wrong by however much of the well was left outside.

### Sampling and campaigns

The fraction of native contacts is available as a collective variable as
well as an analysis, biased over exactly the contacts the analysis
measures, so the coordinate a surface is drawn along is the one the run
reports. Free-energy surfaces over two collective variables, judged one
dimension at a time on the free energy along each with the other
integrated out: a run can fill a torsion thoroughly while the distance it
was also biasing never left one basin, and a refusal names the dimension.
Periodicity is read per variable rather than once for the run.

Point mutations, written as `L99A` or `LEU-99-ALA`, with the original
residue checked against the structure. Numbering travels badly between
constructs, and applying a mutation to whatever sits at that position
produces results describing a protein nobody chose.

Campaign members are collected into one comparison. Where they differ only
by random seed they are repeats, and the spread of their means is set
against the error each run estimated for itself; where they differ by
system or parameter that spread is the result rather than an error, and
the record says which it decided and why.

### Provenance

The manifest records the versions of the packages that decide a number --
mdtraj, OpenMM, RDKit and the rest -- read from what was loaded rather
than probed, because what ran is what produced the numbers. A benchmark's
interaction table proved to differ between machines with identical
settings and identical perceived chemistry, and the record could not say
which environment produced which answer. Demonstrable and undiagnosable is
the worst combination, and this closes it for runs made from here.

A residue's interaction occupancy is exported as the union of its atom
pairs' frames, in `pl_interactions_by_residue.dat`. Read from the pair
table alone that union can only be bounded from both sides, and residues
touched through many atoms carried intervals wide enough to swallow the
difference under test.

### Validation, as a measurement

A guardrail corpus that reports both rates: thirteen studies with one
named defect each and seven ordinary ones where the right answer is
silence, with the expected response written down before execution.
Detection thirteen of thirteen; false refusals none of seven. Sensitivity
alone was never evidence, because a checker that refuses everything scores
perfectly on it.

Running the corpus found a metadynamics run whose coordinate never left
one basin passing the recrossing gate on movement within that basin -- on
a count whose own definition string said it measured whether the
coordinate moved rather than whether it changed state. The
two-dimensional path had been given a single-minimum reason and the
one-dimensional path had not.

The cross-tool comparison used for the benchmark now lives in the
repository, with its pre-registered thresholds under test, alongside a
comparison of one study run in several environments.


## [2.5.2] — 2026-08-13

Written after the fact, on 2026-08-16. This release went out without an
entry, which is how the conda recipe stayed on 2.5.1 through two releases:
the check that keeps the recipe level compares it against the changelog's
latest release, and both were equally out of date, so it passed.

The release that made the test suite run the physics it claims to test.
Optional scientific dependencies were installable and absent from
continuous integration, so whole families of chemistry and physics tests
skipped silently while the code read as tested -- the same defect found
three times over, in rdkit, then propka, then OpenMM itself. They are in
the test environment now, and the first all-green matrix followed.

Workers start from a clean interpreter rather than a forked one, which is
what let the spawn-based platforms run the suite at all, and a test that
hangs is bounded by a timeout rather than by a person noticing.

Documentation caught up with the code across nine files, and the README
was rewritten to say what the software is for before it says what it has.

Container images are attached to the release rather than parked as build
artifacts, after a mis-click left a 1.26 GB image expiring in ninety days
with no way to reach it from the release page.

## [2.5.1] — 2026-08-12

Everything a run tells you, told earlier and told better.

Five things worth knowing before a run starts now appear while the settings
are still choices, in the GUI beside the control they concern and in the run
before its first phase: a metal this force field will not hold in its site, a
box too small for the cutoff, a switching function the force field does not
want, a ligand with no chemistry, a density that will never be equilibrated.

A ligand supplied as a file is placed where the structure has it, not where
the file's own coordinates lie. An ideal component from the Chemical Component
Dictionary carries the chemistry a PDB cannot express and an arbitrary pose;
using that pose put a benzene seventeen Angstroms from the cavity it belonged
in, and the run succeeded. The same component appearing more than once -- a
cofactor in each half of a dimer -- takes successive copies rather than
declining.

A run lists the platforms OpenMM found and, where one is missing, what is
known about why. An installation whose plugin directory has moved offers only
the Reference platform and reports no failures, because it never looked: the
run is correct and about a hundred times slower, and nothing says so.

The nonbonded cutoff comes from the force field. CHARMM36 is developed at
1.2 nm with switching from 1.0; the AMBER force fields are developed with hard
truncation and are not switched at all.

Six messages that named a problem and stopped now say what to do about it: a
fetch with no route to the internet, a ligand's chemistry that cannot be
looked up, `ligand` given a residue name, `--include` used twice, an analysis
name no analysis has, and a structure that is not there.

An image carrying the whole stack -- including the OpenFF toolkit, which is
not on PyPI -- is attached to each release, for machines that cannot reach
conda-forge.


## [2.5.0] — 2026-08-10

**Recompute any metadynamics or umbrella result on a torsion or an angle.**
Separations on a periodic coordinate are now measured the short way round, in
the umbrella window stitching, the free energy surface, the bias each frame
felt, and the offset that corrects for it. Results on a distance or a radius
of gyration are unaffected, as are torsion studies confined to part of a turn.

Metadynamics recrossings are counted as travel between the two deepest basins
rather than past a fixed threshold, and the record names the basins.

The nonbonded cutoff comes from the force field: CHARMM36 at 1.2 nm with
switching from 1.0, AMBER hard-truncated at 1.0 with no switch. An explicit
setting still wins.

`workers` implies parallel execution and each worker takes a share of the
machine's cores. Capping groups survive setup and count as polymer.
`--force-overwrite` replaces `--force`, which still works. Analyses that
superpose are skipped where fewer than three atoms match. PLUMED's setup goes
to `simulation/plumed.log`. A study prints a progress bar.

Documentation leads with the config: one file describes a study, and the GUI,
the CLI and the Python API each build one and each run all four phases.


### Added
- **A metal in a protein site says the force field will not hold it there.**
  Standard force fields treat a metal ion as a point charge with
  Lennard-Jones terms and nothing else. That is enough for a carboxylate cage
  and often not for a metal held by histidines, so the ion drifts out of its
  site while the fold stays intact, the RMSD stays flat, and nothing else in
  the run reports it. Measured on thermolysin over 20 ns: all four calciums
  held their sites to within a tenth of an Angstrom, and the catalytic zinc
  lost His142 in the first production frame and never recovered it. Setup now
  measures which metals are actually coordinated -- rather than assuming from
  the residue name -- and names them, with the remedies. Salt stays silent.

- **The config is the study, said where somebody looks.** The README and the
  documentation index now lead with it: one file describes a study completely,
  and the GUI, the command line and the Python API each build one and each run
  all four phases. None is the primary interface and none is a subset -- they
  are generated from a single declaration, which 53 parity tests already
  enforced and nothing stated. The GUI page also understated itself: 159
  options across 15 analyses, when there are 200 across 19, and no mention of
  the 100 phase settings at all.

- **PLUMED's setup is kept beside the run.** Forty lines -- which atoms the
  collective variable is built from, the hill width, the pace, the bias
  factor -- written from C++ straight to the file descriptor, arriving in the
  middle of a progress bar. It goes to `simulation/plumed.log`: it is the only
  independent statement of what PLUMED actually did, and reading `TORSION
  between atoms 7 9 15 17` in it is how a psi selection was confirmed correct.

- **A study reads its own curve.** `pmf.json` carried a free energy and left
  the reading of it to whoever opened the file, which is how it got misread.
  The grid spans wherever the coordinate went, the windows covered a part of
  it, and a minimum taken across the whole grid references a region nothing
  visited -- a real study looked to have a 164 kJ/mol barrier that way,
  against 11 measured where the windows actually were. It now records the
  covered range and a summary: the barrier, where it sits, and every minimum
  sorted by depth. The `pmf` analysis reports them instead of only drawing a
  line.

- **A closed turn measures itself.** The two ends of a full period are the
  same place, so their free energies must agree. They arrive there from
  different windows through a chain of joins and nothing forces them to, which
  makes the difference a measurement rather than a fault: it is what the
  study's statistics are worth. Reported, not constrained -- forcing the ends
  together would make the number zero and take the information with it. A
  well-sampled synthetic profile closes to nothing on its own; a real study of
  0.2 ns windows closed to 2 kJ/mol, which is that study's uncertainty stated
  honestly. A partial turn carries `None` rather than zero, because "this was
  never a circle" and "this closed perfectly" are opposite claims.

- **The simulation phase now says why each stage exists.** `explain.py` opens
  by saying a pipeline that does all this silently "teaches nothing", and that
  held for setup and not for simulation: the entries for minimisation, NVT,
  NPT, production and the ensemble were written, and none of them could be
  reached. The runner announces through a callback carrying a message and
  nothing else, and the presenter could print an explanation from `step` but
  not from `info`, which is what stages use. Both ends existed and were not
  joined. A real run explained its protonation and its solvation, then went
  quiet for the twenty minutes in which the ensemble is chosen.

- **What NVT and NPT are for, and what choosing one does to production.**
  Both steps had an explanation and neither had a reference. They now cite
  the LiveCoMS best-practices guide and the Monte Carlo barostat OpenMM
  actually uses, and the NPT text carries the measured number rather than
  calling the error "usually a little wrong": solvation packs a box about ten
  per cent short of water, and only a barostat corrects it.

  A third explanation covers the question neither answered -- why you would
  run only one. NVT production is legitimate at a density you know is right,
  and the way you learn that density is to run NPT first and take the average
  box size from it. Going straight to NVT is a different thing entirely: it
  fixes the box at whatever solvation produced. That is the arrangement two
  runs here used, at 0.92 g/mL, and it is the one nobody intends.

- **The README says what a biased run's averages mean.** The front page
  listed the three enhanced sampling methods and what each output is and is
  not, and stopped there -- so the most distinctive thing the analyses now do,
  correcting those averages back to the ensemble somebody actually wanted, was
  not on it. The closing paragraph now names the harder case too: a run that
  does not support the thing it was for is told so in those terms.

- **The reweighting is documented.** What the analysis phase writes to
  `analysis/reweighted/`, the estimator it uses and why it carries the c(t)
  offset, which analyses are corrected and which are not, and why an umbrella
  window and a steered pull cannot be. The two details that are easy to get
  wrong are stated rather than left implicit: weighting by the final surface
  inflates early frames, and without c(t) the weights rank frames by when they
  were written instead of by where the system was. Pinned by tests, so an
  analysis that gains a correction and does not gain a sentence fails.

- **Each enhanced-sampling method reports the result it exists to produce.**
  A metadynamics run wrote its free energy surface to JSON and stopped there:
  no figure, no entry in the analysis manifest, no mention in the report.
  Sixteen analyses of the trajectory each produced a curve and a plot, and the
  one result the run was for did not. The same gap held for an umbrella
  study's potential of mean force and a steered pull's work.

  There are now three analyses -- `pmf`, `metad_surface` and `steered_work` --
  each reading what the biased run itself recorded rather than recomputing it,
  each drawing it, and each running only where such a run produced one. They
  are not analyses of the trajectory and do not need a ligand.

- **A biased trajectory says what it is.** The methods section described
  restraints well and said nothing at all about the three methods where
  biasing is the entire point. Ten analyses were reported beside the free
  energy with no distinction between them, and a reader would take a mean
  RMSD over a metadynamics run as a measurement of the system.

  The three are not alike, and one caveat covering all of them would be wrong
  about two. Metadynamics deposits a known bias, so the unbiased ensemble is
  recoverable by weighting. An umbrella window describes a system held where
  it was put, and what combines the windows is the free energy rather than an
  average across them. A steered pull is not an equilibrium ensemble at all.
  Each now gets the paragraph that is true of it.

- **The restraint ladder steps across equilibration rather than at its
  boundaries.** The strength was sampled at two points, before NVT and before
  NPT, so a four-rung ladder reached the first and third rungs and never the
  others. With `npt_steps: 0` the second sample sat inside a branch that never
  ran, and the restraint held at full strength through all of equilibration
  and dropped to zero at production -- the release all at once that a ladder
  exists to prevent, from a setting the user had written out in four steps.

- **The GUI cites the software.** The report, the slides and `fastmdx info`
  all print the citation and the GUI printed none, which made the interface
  the documentation sends a new user to first the one that never said how to
  cite the work. There is a Cite page with the reference, the DOI and the
  BibTeX entry, and the report's own dashboard carries it in its footer.

  Filled by the server from the same constants, because writing it into the
  page would have put a fourth copy beside the report's, the slides' and the
  CLI's. There were already two copies of the BibTeX entry; it is now declared
  once beside the citation it belongs to, and a test fails if it is written
  out anywhere else.

- **A progress bar during molecular dynamics.** The part of a run that takes
  the time announced how many steps it was about to take and then said nothing
  until the stage ended -- half an hour of a terminal that looked exactly like
  a hung one. Each stage now steps in chunks of a fiftieth and reports how far
  through it is, at what rate in ns/day, and how long is left, so the decision
  to wait or to stop can be made in the first few seconds rather than at the
  end.

  On a terminal it is one line, rewritten. Where the output is a file -- which
  is where a worker's output goes when several run at once -- a line of
  carriage returns is unreadable, so it prints at tenths instead.

- **A mean says how much of a run is behind it.** Ten analyses averaged over
  the whole production run without asking whether the system had settled by
  the time the averaging started, or how many *independent* observations the
  average rested on. Frames are not independent: a trajectory written every
  picosecond from a system decorrelating over a hundred has a hundred times
  fewer independent samples than frames, and an error computed as though each
  frame counted is understated -- six-fold on a test series, which is how a
  difference between two systems becomes significant on paper without being
  real.

  Both questions have one answer. The statistical inefficiency is the number
  of frames per independent sample, so it fixes where the relaxation ended
  (Chodera, J. Chem. Theory Comput. 2016, 12, 1799) and what the mean is
  worth. Below ten independent samples the mean describes the run rather than
  the system, and it is refused.

  Recorded by the base class for any analysis declaring that it produces one
  value per frame -- six of the sixteen -- so `findings` carries the mean, its
  error, the frames discarded and the independent samples behind it. Declared
  rather than inferred from the array's length: a per-atom result on a
  trajectory with as many frames as atoms would otherwise be summarised as a
  time series, and the numbers would look right.

  A run too short to measure its own correlation time is refused separately,
  because that failure flatters: the inefficiency comes back too small and the
  sample count too large. On a test series with a true inefficiency of 2000,
  four thousand frames gave 361 and an apparent eleven independent samples
  where the truth was two.

- **A metadynamics run produces a free energy surface, or refuses one.** It
  wrote PLUMED's HILLS and COLVAR and stopped: nothing read them back, so the
  module said "a run that has not converged has no free energy" while offering
  no free energy either way, and whoever wanted a surface summed the hills
  themselves and got one with nothing attached. Umbrella sampling went from a
  config block to a curve or a refusal; this went to a pair of files.

  Three conditions, each answerable from what the run already writes: the
  hills must have decayed, so the bias has flattened rather than still filling
  the landscape; the surface built from three quarters of the hills must match
  the one built from all of them; and the system must have crossed between the
  ends of the range more than once, because a barrier crossed once has been
  observed once. The evidence is written down beside the verdict either way,
  so a borderline run can be judged rather than only rejected.

- **A run records which code made it.** The manifest carried the version
  string and nothing else, and setuptools-scm writes that at install time --
  so an editable install carries whatever it was when `pip install -e .` was
  last run. A study of ours came back stamped `2.3.0` for seven windows that
  used shared setup, a feature `2.3.0` did not have: the manifest named a
  version in which the run could not have happened, and it is the number the
  report's reproducibility section prints.

  Where the package was imported from a checkout, the commit is recorded
  beside the version, and so is whether the tree had uncommitted changes. The
  checkout is found from the package rather than the working directory,
  because a run started inside another repository would otherwise record that
  repository's commit -- a precise claim about the wrong code, which is worse
  than recording none. A dirty tree is reported rather than refused: refusing
  would block the runs developers make all day, and a commit beside
  uncommitted changes does not describe what ran, so saying so is what keeps
  the commit from being decorative.

- **The banner says how to watch the run.** It computed the dashboard address
  and discarded it, on the reasoning that the GUI prints its own -- true while
  a server is running, and no help to somebody who has just started a run.
  Where none is running it prints the command that starts one, pointed at this
  run's output; where one is, the address.

### Changed
- **One page for one run.** Overview and Live Simulation showed the same run,
  and the top bar showed it a third time: three places to look for one answer,
  and neither page complete on its own. They are one page now, with what is
  happening at the top -- progress, charts, health, the structure -- and what
  has been recorded beneath it. The panels were moved rather than rebuilt, so
  every element the script reads is where it was. Two cards were both called
  progress; one is a bar for the running stage and the other a table of
  phases, and they now say so.

- **Watching a run is on by default.** The live dashboard could show nothing
  unless somebody knew to turn on a setting called telemetry -- a word that
  elsewhere means data sent to a vendor, and here means four files written
  into the run directory for the local page to read. It cost a tenth of a per
  cent, measured on a solvated system over 2,000 steps with and without, and
  the frame history is capped, so the only thing the default saved was the
  ability to watch.

- **The GUI asks to be cited where somebody will see it.** The citation page
  existed and was the last item in the sidebar, beneath Documentation and
  GitHub under a heading reading Tools -- so the one thing a scientific tool
  most needs its user to find sat after the two links that navigate away from
  it. It comes before them now, and the sidebar footer, which shows on every
  page, carries a line linking to it.

- **The interface is called the GUI.** Documentation and comments used "the
  browser" for both the interface and the thing it renders in, so the three
  interfaces read as "the command line, a config file, and the browser". A
  browser tab and the `--no-browser` flag are the literal thing and keep the
  word; everything else naming the interface says GUI.

### Removed
- **The `datasets` package.** It promised a Trp-cage trajectory that was never
  bundled: `TrpCage.traj` returned the path to a file that had never existed,
  from v0.1.0 through v2.4.0, so reading it gave a plausible string and
  passing it anywhere gave a file-not-found from inside a trajectory reader.
  Nothing replaces it. FastMDXplora fetches a deposited structure and
  simulates it, so a reference trajectory carried in the distribution would be
  megabytes of wheel for something one command produces --- and a reference
  system is a PDB identifier, not a file.

### Fixed
- **The reported free energy surface was summed the long way round.** The
  periodic separation was added to `surface_from_hills` and the only two
  places that call it were left on the default, so the number every run
  reported came from the arithmetic that had just been fixed. A converged
  10 ns metadynamics run on alanine dipeptide's psi reported 60.7 kJ/mol; the
  same hills give 25.8. Every report, dashboard, slide deck and bundle
  downstream carried the wrong figure, and the analysis phase does not
  recompute it -- it reads what the simulation phase wrote, so re-running
  analysis reproduced the error with a fresh timestamp.

- **A recrossing was counted past a line rather than between states.** The
  thresholds sat a quarter of the way in from the extremes of the hill range,
  which describes the grid and not the system. On a full turn that put them at
  -90 and +90 degrees, and a run whose minima were at -17 and 155 had one of
  them inside the dead band. The count is now travel between the two deepest
  basins, each frame assigned to the nearer one measured the short way round.
  The same run: 925 became 349, against a threshold of 4.

- **Two more analyses fitted a rotation to one point.** `cluster` and `dimred`
  superpose on `name CA` exactly as `rmsd` and `rmsf` do, and were not gated
  when those were. A capped alanine was clustered on identity rotations,
  sklearn found one distinct cluster where five were asked for, and the run
  reported `ok`. The test now asks the source which analyses superpose rather
  than trusting a list.

- **`precision` was reported as applied when the platform has no such
  setting.** OpenMM's CPU platform offers `Threads` and `DeterministicForces`
  and nothing else. The banner now says what was applied, and the diagnosis
  after a non-finite coordinate no longer suggests double precision there.

- **A path was handed back with its separators changed.** The directory the
  banner suggests watching was split with `pathlib` and rebuilt, which
  normalises separators, so a Windows caller who wrote `../runs/study` was
  given a correct path that was not the one they typed. Found by Windows CI,
  on a function three green macOS runs had passed.

- **Every force field got the same cutoff, and two of the four were wrong for
  it.** The default was 1.0 nm with switching from 0.9, applied to all of
  them. CHARMM36 is developed at 1.2 nm with switching from 1.0, so it was run
  0.2 nm short with the switch in the wrong place; the AMBER force fields are
  developed with hard truncation and were being switched, which moves a run
  away from the parameterisation rather than towards it.

  This is not a preference. A force field is fitted with a particular
  treatment of the truncation and the effects of that truncation are
  compensated in its other parameters, so the scheme belongs to the force
  field rather than beside it -- and CHARMM36 at AMBER's cutoff is a different
  force field from the one that was validated. Each registry entry now carries
  its own, an explicit `nonbonded_cutoff_nm` or `switch_distance_nm` still
  wins, and the run says which scheme it used and why.

  What OpenMM applies is the potential-based switching function; CHARMM's is
  force-based, and the toolkit does not have it. Lee et al. say so directly in
  the CHARMM-GUI Input Generator paper and prescribe this protocol for OpenMM
  regardless, having tested a range of cutoff schemes against CHARMM's own
  results. Naming it "CHARMM's switching" would claim a function that is not
  there.

- **A torsion study that covered the whole turn returned a ramp.** The bias
  on a window was `0.5 * k * (x - centre)**2`, a straight-line subtraction. On
  a circle that is wrong at the wrap: a sample at +170 degrees is ten degrees
  from a window held at -180, not three hundred and fifty. The code charged it
  933 kJ/mol instead of 0.76 -- a Boltzmann weight wrong by a factor of
  10^162 -- so that window's free energy was pushed up and every join after it
  inherited the error.

  Twelve windows tiling a full turn of alanine dipeptide's psi returned a
  monotonic slide of 180 kJ/mol with no minimum anywhere in it, and every
  check passed: twelve runs finished, no unsampled bins, every overlap above
  the threshold, no refusal. A tool that refuses when it cannot support a
  claim produced a confident wrong one. Corrected, the same windows give two
  minima at -15 and 159 degrees and two barriers between them, 10.4 kJ/mol one
  way round and 23.7 the other.

  The scope is worth stating precisely: a study confined to part of the turn
  is unaffected. The nine-window study before this one kept its windows away
  from the wrap and gave 11.0 kJ/mol before the fix and 11.5 after -- the
  difference being the periodic distance now applied throughout, where
  subtraction had been merely close. It also found the easier of the two
  barriers by luck of which arc it happened to cover.

- **Asking for workers did not ask for parallelism.** `mode` defaulted to
  sequential and `workers` was read separately, so `workers: 3` ran the runs
  one at a time and said nothing about it. Nobody sets a worker count wanting
  one at a time, and nobody lists GPUs to leave all but one idle. `mode`
  written out still wins.

- **Parallel workers competed for the whole machine.** OpenMM's CPU platform
  takes every core it can see, and a pool of workers each doing that
  oversubscribes by the worker count -- so `workers` could not be used well on
  CPU at all. Each worker is now given `cores // workers` threads, set in the
  worker process because the libraries underneath read it once at import.

- **Capping groups were stripped as heterogens.** ACE, NME and the rest
  terminate a chain and are part of the molecule. Removing them is right for
  buffer and cryoprotectant and wrong here: it left a bare alanine wearing
  atoms from its caps, and the run failed with "no template found for ALA",
  naming the residue that survived rather than the two that did not.

- **A rotation was fitted to one point.** RMSD and RMSF align on `name CA`,
  and a molecule with one alpha carbon has no superposition. MDTraj's C
  extension printed "UNCONVERGED ROTATION MATRIX. RETURNING IDENTITY" once per
  frame -- thousands of lines in a window's log -- and returned distances
  measured against no alignment at all, which look like results. Both now
  declare a minimum of three atoms and are skipped below it, the way a chain
  too short to have a fold already is.

- **`--force` did not say what it would force.** It is `--force-overwrite`
  now, with the old spelling kept as an alias so existing scripts still work.
  Three refusals still named the old one, which is worse than either name
  alone: it sends a reader to look for something the help no longer lists.
  A test scans for stragglers, because a rename is exactly the change that
  leaves messages behind.

- **A study printed a sentence a minute for an hour.** Nine windows on a
  laptop produced sixty near-identical heartbeat lines, burying the ones that
  mattered -- the windows finishing, and anything that went wrong. It draws a
  bar instead, redrawn in place where there is a terminal to redraw on and
  written out in full where the output is a file.

- **The banner said to watch a directory that would not change again.** An
  umbrella study prepares one system every window shares, and the preparation
  announced where it writes: accurate, and a second of setup finished before
  anybody could type the command. It points at the study now.

- **The NPT explanation gave one number where the effect is not one number.**
  It said solvation packs a box "roughly ten per cent short of water", from
  two runs that happened to sit at the same padding. Measured against OpenMM
  directly across box sizes, with and without a solute: pure water packs at
  0.96 to 0.99 whatever the size, a solute at 1.0 to 1.2 nm of padding brings
  it to about 0.90, and the same solvation at 2.0 nm reaches 0.96. The gap is
  the vacuum shell left around the solute, and it matters in proportion to
  how small the box is -- so it is described that way now, and the run
  reports its own number rather than a claim standing in for it.

- **The reconstructed bias was 11.1% too large on every well-tempered run.**
  PLUMED does not store the height it deposited. For a well-tempered run it
  stores that height multiplied by y/(y-1), so that summing HILLS gives the
  free energy directly -- which is the convention the free energy surface
  relies on and which stays. Reconstructing the *bias* needs it undone, and it
  was not: a run asking for 1.2 kJ/mol had 1.333 in HILLS, and every bias
  summed from that file was too large by the same ninth.

  It does not cancel. Both V and c(t) scale by the same factor, so their
  difference scales too, and the weights go as exp((V - c(t))/RT) -- a scaled
  exponent is an effective-temperature error, which sharpens the weights,
  understates the effective sample size and biases every average resting on
  them. Found by comparing against PLUMED's own record of the same quantity on
  a real 1L2Y run, which disagreed by 11.5% of the bias range while every unit
  test passed, because the test fixture wrote HILLS the convenient way rather
  than the way PLUMED writes it. The fixture now writes what PLUMED writes.

- **A hill was felt at the instant it was laid.** PLUMED prints the bias for
  a step before depositing that step's hill, and HILLS and COLVAR usually
  share a stride, so counting the hill as already felt was wrong on every
  row. On a real run it left the reconstruction out by 1.200 kJ/mol against
  PLUMED's own record -- exactly the configured hill height, which is what
  identified it once the larger height-convention error was removed. The
  frames and the c(t) checkpoints now take the same boundary, and the test
  fixture computes its reference bias the way PLUMED reports it rather than
  the way that was easier to write.

- **The collective variable was recorded as `cv`.** That is PLUMED's label for
  the column, not the name of what was biased, and it is what the provenance
  record carried. The configured name is used where it can be found, with the
  label kept beside it.

- **A run did not record its own box.** The setup record kept the atom count
  -- added because a methods section has to state it and it was only ever
  logged -- and not the periodic cell, which a methods section states for the
  same reason. Diagnosing a failed run meant reading CRYST1 out of
  `solvated.pdb` by hand to find out whether the box had ever been big enough
  for the cutoff. It now records the vectors, the perpendicular widths, the
  volume and the largest cutoff the box can carry. The widths matter rather
  than the edge lengths: for a rhombic dodecahedron the smallest width is the
  edge over root two, so reading the edge alone overstates the room by 40%.

- **The line announcing a bias said it was happening, not that it would.**
  All three methods print where their PLUMED script is written, which is
  before minimisation, in the present tense -- "Metadynamics biasing
  radius_of_gyration". Biasing is added just before production and
  equilibration runs unbiased, correctly, but the log read as though the bias
  were live from the first step. It sent the diagnosis of a real failed run
  off after the bias for a while when equilibration was the only thing that
  had run. All three now say which stage they apply to.

- **A NaN raised by the integrator never reached the diagnosis written for
  it.** The module that reads a failed state -- which atoms went non-finite,
  what residues they belong to, and what that points at -- was wired only to
  the check that runs at a stage boundary. OpenMM detects a non-finite
  coordinate during integration and throws, so that check never ran, and the
  common way a simulation dies fell through to the generic list of settings to
  try that the diagnosis exists to replace. A real 1L2Y run hit it after
  eighteen minutes and was told to lower the timestep, lower the temperature,
  raise the friction or turn off NPT, without anything knowing which applied.

  Both `step()` sites now recover the state from the context, which survives
  the exception and still holds the coordinates that went wrong. OpenMM's own
  message is kept beside the diagnosis rather than replaced by it: it says
  what the integrator noticed and links to its FAQ, while the diagnosis says
  which atoms it happened to.

- **An umbrella window and a steered pull reported their averages as though
  the run had been ordinary.** Metadynamics gained a reweighted column and an
  effective sample size beside every mean; the other two biased methods gained
  nothing, so their dashboard rows read `RMSD` exactly as a plain simulation's
  would. That is the worse case rather than the milder one: a window is held
  where it was put and a pull is not an equilibrium ensemble at all, so unlike
  metadynamics there is no corrected number to set beside the raw one.

  The analysis phase now records that a run was biased even where it cannot
  undo the bias, naming the method from the PLUMED script it wrote. The report
  leads with what the averages are not, the dashboard labels every metric as
  being of a biased ensemble, and neither invents a corrected column -- which
  would be the same numbers under a heading claiming otherwise. The wording is
  the methods section's own, so the two cannot drift apart.

- **Two config spellings with one meaning were refused.** A phase block
  present but empty -- `analysis:` with only a comment under it -- parsed as
  null and was rejected, while leaving the key out entirely was accepted:
  two spellings of the same intent behaving differently, when an option set to
  null is already read as "use the default". And `--include setup,simulation`
  reached the validator as a single string, because argparse takes a
  comma-separated list as one item. No phase or analysis name contains a
  comma, so neither reading is ambiguous. Both are now settled before
  validation, and a block of the wrong type -- a number, a list -- is still
  refused, because that is a real mistake rather than a spelling.

- **Metadynamics did not run at all.** The collective-variable plan was bound
  to the name the stage plan already used, so the next line to subscript it
  raised `'MetadynamicsPlan' object is not subscriptable`. The feature failed
  on the first line of use. Thirty-eight tests covered the module and
  twenty-three the surface; none of them ran the runner, which is where the
  two names met. A test now runs it.

- **A steered pull's work record was lost to a race.** PLUMED buffers its
  output and writes on teardown, and the record was built at the end of the
  simulation phase -- before the force was finalised. `COLVAR` existed, held
  no rows, and the record was silently not written; run by hand afterwards on
  the same file it worked. The pull now flushes as it goes.

- **A metadynamics refusal was cut mid-sentence.** Clipped at 160 characters,
  it lost the clause saying the output is still a usable snapshot of the
  filling. This is the one message whose only job is to explain why there is
  no surface, and a refusal that runs long is a refusal with something to say.

- **The surface's drift was judged where it means least.** Convergence was
  assessed over the whole grid, including regions far above the minimum that
  are visited rarely and move by several kJ/mol however long the run. Drift is
  now judged within 20 kJ/mol of the minimum, with the whole-grid figure still
  reported beside it.

- **A solvated tripeptide passed the fold gate.** The check counted every
  residue in the box -- 529 for a tripeptide in water -- so a chain far too
  short to have a fold was let through, and the Q-value analysis then sliced
  to the solute, found three residues, and failed. It counts the solute's
  residues now, and skips rather than errors.

- **Documentation that had gone stale without anything noticing.** The
  collective variables were listed as five in three places when there are
  eight, and the README said eight, so the two contradicted each other. The
  analysis count had outlived three additions. `pmf`, `metad_surface` and
  `steered_work` were filed under "Protein and ligand together", where a row
  lands if it is appended to the end of the file, implying they need a ligand.
  Each claim was true when written. They are now checked by tests, because a
  count is exactly the kind of thing that goes wrong quietly.

- **A page watching a run said every phase was "Not run".** It showed that
  run's energy, its temperature and its speed in ns/day above a table
  reporting nothing had happened. The table reads the manifest, and the
  manifest is written when a run finishes -- so "Not run", which is a claim
  that a phase did not happen, stood in for "has not finished". A phase in
  progress now names its stage, the ones before it are complete because a run
  that is simulating has finished preparing, and the ones after are pending.
  An empty directory still reads as not run, because that is a different
  thing.

- **The chart titles were drawn over the charts.** Absolutely positioned at
  the top-left of each canvas, each sat exactly where the chart draws its
  y-axis labels, and the two overlapped as soon as there was data to label.

- **The GUI re-read the whole trajectory on every mount, and said so.** Its
  terminal filled with `dcdplugin) detected standard 32-bit DCD file`, a pair
  of lines every few seconds for as long as it was open. The lines are VMD's
  DCD plugin, which MDTraj wraps, announcing every file it opens on the
  C-level file descriptor where Python's logging cannot reach it.

  The noise was the symptom. The viewer asked for the playback payload with
  `force=1` whenever the browser did not already hold one, so every mount and
  every reload bypassed the disk cache and re-streamed the trajectory to
  rebuild a file already sitting beside it. Force means the user asked for a
  rebuild. The reader is also silenced, so a legitimate read no longer writes
  to a server's terminal.

- **The Live Simulation page rendered an apparatus for reading data it did
  not have.** Opened on a run without telemetry it showed every field --
  current stage, current step, total planned steps, frames written, simulation
  time, elapsed time, checkpoint, last update -- reading "not available",
  twelve of them, above empty charts. It now says why, once, and shows nothing
  else.

  And it explained the absence by advising the reader to start the dashboard
  during a simulation, which is what somebody looking at that page has just
  done. Live telemetry is written only when a run asks for it and that is off
  by default, so the advice sent them to repeat what had already failed. The
  message names the setting and the flag that turn it on.

- **The reproducibility section implied a rerun would reproduce the study.**
  It gives an equivalent one. Solvation places water by a procedure that
  cannot be seeded -- OpenMM's `addSolvent` takes no seed -- so the same
  configuration run twice gave 37,251 atoms and then 37,763, with
  `random_seed` fixed both times: the seed fixes the dynamics, not the
  solvent. The section says so, and names what does repeat a study exactly,
  which is to simulate from the system it prepared.

- **The same observable was reported twice in one document with two different
  means.** A real study's RMSD read 0.08895 in the convergence table and
  0.09461 in its own results section, both labelled the mean, with nothing to
  say why. The table averaged the whole series; the per-analysis finding
  discarded the relaxation first, as the method requires. The table now takes
  the same settled part, so the two agree by construction, and it says how
  many frames were discarded. Drift is still measured over the whole series,
  since that is the question of whether the run was still relaxing.

- **The summary called a run settled that held six independent samples.**
  Settled and adequately sampled are different questions, and it reported only
  the first: a study whose RMSD held six independent samples and whose density
  held ten was described as having entirely settled. It now says both.

- **A study of one system printed one line and then nothing.** Each run's
  output goes to its own log so that several running at once do not interleave
  into an unreadable screen -- and that was applied to a single run too, which
  has nothing to interleave with. A config naming one system therefore said
  "Exploring 1 molecular system" and went quiet for as long as the run took.
  Output is redirected only where it would collide.

- **The reference conda recipe had fallen behind the feedstock.** It exists
  so a dependency added here reaches the package, and the traffic runs both
  ways: the feedstock learns what the conda-forge solver does and what its
  review asks for, and two such lessons had not come back. Its tests import
  the small-molecule stack, because declaring a dependency is not the same as
  it resolving and a broken solve should fail the build rather than somebody's
  first protein-ligand run. And its pip check is disabled, because
  openff-toolkit pulls in AmberTools components declaring numpy<2 against a
  numpy 2.x environment -- a reason recorded there and nowhere else, so a
  regeneration from this copy would have reintroduced a build failure already
  diagnosed. Both are back, with a test for each, and the recipe says
  graphical interface where it said browser.

- **A surface-area calculation that did not finish writing is computed
  again.** On Windows, MDTraj's `shrake_rupley` returns a final frame that was
  not fully written -- a partial value followed by zeros -- on the first call,
  and the same frame complete on a second call to the same trajectory. Frames
  other than the last come back bit-identical.

  The truncated answer identifies itself by how much of a frame reads exactly
  zero: the fault leaves a row like `[0.5354027, 0, 0, 0, 0]`, four fifths of
  it zero against none in the frames around it. Compared against the run's own
  median, because a real protein has buried residues whose surface area is
  exactly zero and which flicker between zero and a little above it as the
  structure breathes. Where a frame stands out the areas are computed again,
  up to five times, and the complete result used with the run recording that
  it had to be.

  Three things about the defect were assumed and all three were wrong. It is
  not confined to the final frame -- frames 0, 2 and 5 have been seen. A
  second call is not reliably clean. And the first attempt to recognise it
  asked whether a residue was exposed in some frames and exactly zero in
  others, which is true of every buried residue in every protein: it refused a
  solvated T4 lysozyme outright, five attempts and eighty seconds before
  giving up, on a run that was perfectly good. A test now measures the rate
  over twenty calls rather than assuming a shape, and its failure message
  carries what a fix would need.

  This is a workaround, not a rescue, and the distinction is the one this
  package draws elsewhere: a failed simulation is diagnosed and stopped
  because a salvaged trajectory looks like one that never needed salvaging.
  Here the wrong answer identifies itself and a correct one may be one call
  away.

  Without it, an unwritten frame pulls a six-frame mean down by a sixth, and
  the number reaching a report, with an error bar on it, looks like a
  measurement. Reported upstream; it affects anyone computing
  solvent-accessible surface area on Windows.

- **A SASA test was asserting a property of MDTraj.** Two routes to a
  per-residue average each called the surface-area calculation once and
  compared the results, so the test was also asserting that two identical
  calls agree. On Windows they did not: by eight per cent on one residue in
  one run, then by fifteen per cent on all five in the next, with the
  per-frame values matching every other platform and the direct route alone
  coming out low. Different Python versions failed each time -- 3.11, then 3.9
  and 3.12 -- which is nondeterminism rather than a version-specific bug.

  The two routes are now given the same areas, so the test asks about this
  package's arithmetic and nothing else, and a separate test calls the
  surface-area calculation ten times on one trajectory and requires the
  answers to be identical. If that one fails, the fault is upstream and the
  test is the reproduction to send there.

- **A mean over frames was accumulated in single precision.** `numpy.mean` on
  a float32 array sums in float32, so the average exposure of a residue lost
  digits over a long run that the per-frame route -- grouped by pandas in
  double -- did not. The two answers then differed in their last figures for
  no reason a reader could guess. Both are in double now.

- **A results section carried a figure and no number.** The mean, its
  uncertainty and the independent samples behind it are recorded for every
  per-frame analysis and were shown nowhere; each analysis now states what it
  measured, with the reason attached where the run cannot support it.

- **An analysis was described as running with default options beside a list of
  the options it ran with.** A `for ... else` runs its else when the loop
  finishes without a break, which is every time.

- **The shareable archive omitted the record of what produced it.** The bundle
  carried every output including the trajectory, and neither `manifest.json`
  nor `resolved_config.yml`: not by exclusion, but because both are written
  once every phase has finished and the bundle is built during the report
  phase, so they did not exist yet. A recipient got thirteen megabytes of
  results with no way to trace them and no file to rerun them from -- while
  the module's docstring said it contained the manifest. They are added once
  they exist.

- **The dashboard header showed the input path** where the report and the
  slides show the system's name. Its output-folder field and its
  `fastmdx gui --output ...` instruction keep their paths: that page is opened
  on the machine that produced the run, and both need one to be of any use.

- **The summary said nothing about the study.** The first section a reader
  reads was "This report was generated automatically by FastMDXplora from the
  outputs of an end-to-end molecular dynamics study" -- a statement about the
  software, in a document about their system. It now says what was simulated,
  for how long, at what temperature, and how much of the run can be
  interpreted, so the caveat arrives before the results rather than six pages
  after them.

- **The slides were a slideshow.** Twenty-one slides carrying twelve figures
  and not one number; three of them displaying filesystem paths from the
  machine that produced them; and the whole deck in 4:3, which shows on a
  modern projector with a black band down each side. The deck is 16:9, the
  path slides state how the system was built and how it was simulated, and a
  final slide gives every observable's mean with its uncertainty and the
  independent samples behind it -- from the same assessment the report uses,
  so the two cannot disagree.

- **The slide outline described a deck that no longer existed.** Three of its
  five sections read "See `setup_parameters.json`". It is built from the same
  content as the slides.

- **The methods section stated a ligand that was never there.** Run on a
  tri-alanine in water it read "The ligand LIG was parameterized with
  openff-2.2.1". Both values behind that sentence are defaults: LIG is the
  naming convention for a ligand if there is one, and the small-molecule force
  field is a property of the protein force field, present whether or not it
  was used. The sentence therefore appeared in every run. It is now written
  only where setup recorded that it prepared a ligand, which is the evidence
  rather than the setting. A methods section is the part of a report that gets
  published.

- **And stated the wrong provenance for the coordinates.** Whether they came
  from the Protein Data Bank was decided by the input being four characters
  long, so a local file named `abcd` was described as a deposited structure.
  Setup records the input form; it is read.

- **The report title carried the author's home directory.** "FastMDXplora
  Study --- /home/aaina/ala3.pdb", on the first line of a document meant to
  be sent to somebody. The title names the system: `ala3`, or `181L` where the
  input was a PDB entry.

- **A requested output that could not be produced left no record.** The
  terminal warned that WeasyPrint was absent and no PDF would be written, and
  the manifest did not: read from its files afterwards, the run showed four
  formats where five were asked for, with nothing to say the fifth had been
  attempted. `not_produced.json` records what was asked for, and why it is not
  there.

- **A message advertised an input the software does not accept.** Asked to
  classify something it did not recognise, setup replied that it expected "a
  PDB file path, a 4-character PDB ID, or a one-letter amino-acid sequence" --
  and a sequence, passed, is recognised and then refused two steps later,
  because building a structure from one needs a predictor this software does
  not carry. The message now says what works, says plainly that a sequence
  does not, and the refusal names what to do instead. Found while checking a
  manuscript's claims against the code, where it had already propagated.

- **One implementation of the correlation statistic, and one verdict from
  it.** The report layer already measured independent samples from the
  autocorrelation time; a second implementation was written for the per-frame
  analyses before that was noticed. They agreed to two decimal places on every
  correlated series and disagreed on a constant one, where the report layer
  was right -- a series that never changes is one observation however many
  frames of it there are. There is now one function.

  They also asked differently whether a series can measure its own correlation
  time. The report's rule was a tenth of the run, which is the usual working
  limit and lets the flattering case through: a series with a true correlation
  of 2000 measured 361 over 4000 frames, and 361 is under a tenth of 4000. Both
  layers now halve the series and ask whether the estimate moves, so one run
  cannot be measurable in the report and unresolved in the findings.

  It lives at the top level, beside the other cross-cutting modules, rather
  than inside the analysis package: nothing registers it, it produces no
  figure, and the report asks it the same question the analyses do.

## [2.4.0] — 2026-08-05

This release is about making a simulation go where an ordinary one will not.

Most of what is interesting in a molecular system happens too rarely to see.
A ligand unbinds once a second and a simulation runs for a microsecond, so
plain molecular dynamics watches the bound state fluctuate and learns nothing
about leaving it. Enhanced sampling pays for the rare event with a bias, and
the whole difficulty is knowing what the biased run entitles you to say.

Three methods arrive together, and each is explicit about what its output is
and is not: metadynamics gives a free-energy surface if the bias converged,
steered MD gives a pathway and the work along it and *not* a free energy, and
umbrella sampling gives a potential of mean force if the windows overlap. That
last one refuses more often than it produces -- which is the point. A seven-
window study of benzene leaving the T4 lysozyme cavity was refused here
because two adjacent windows shared no sampling at all, and a tool that
returned a curve for it would have drawn a line through a region nothing
visited.

### Added

- **Umbrella sampling, from a config block to a free energy.** One block
  expands into a run per window, which is the shape the batch machinery
  already runs, so scheduling, parallelism and per-GPU pinning come from the
  code that already does them. Each window writes its own PLUMED, the COLVARs
  are read back, the approach to each window is discarded, and the sampling is
  recombined. Verified end to end from files on disk: a barrier of
  10.1 kJ/mol against a known 10.0.

  Four refusals -- windows that do not overlap, a missing window, several
  systems at once, and two ways of biasing the same coordinate. A gap is told
  apart from its commonest cause: windows that never reached their centres,
  which want the opposite remedy from windows that simply do not touch. And
  nothing is concluded from histograms a run did not fill -- below
  `minimum_samples` the overlaps are reported and no free energy is offered,
  because an overlap from tens of points is noise given a decimal place.

  The block's own settings are checked, which nothing had done: a one-letter
  misspelling of `minimum_overlap` was accepted, ignored, and the study
  stitched at the three per cent default while its author believed it had
  demanded fifteen. Every refusal above could be switched off by a typo.

  How much overlap is enough is a judgement about how much evidence a joint
  needs, so `minimum_overlap` belongs to whoever is making the claim; three
  per cent is enough to stitch and it is thin. The refusal states the
  threshold it applied, so a genuine gap can be told from a strict setting.

- **One prepared system for a set of umbrella windows.** Seven windows of one
  study came out with 37,212, 37,254, 37,436 and 37,445 atoms: four different
  systems for one measurement. Solvation does not place water the same way
  twice, so preparing each window separately makes part of the difference
  between windows the solvent rather than the restraint. The system is
  prepared once into `shared_setup/` and every window simulates from it.
  `simulation.prepared_from` is an ordinary setting, useful on its own for a
  system prepared elsewhere.

- **Steered MD.** A spring attached to a collective variable, with the anchor
  moved, dragging the system whether or not it wants to go. It gives a pathway
  and the work along it, not a free energy: the work depends on how fast the
  anchor moves, and a single fast pull spends most of it pushing water aside
  rather than on the interactions of interest, overestimating the barrier.
  Jarzynski recovers a free energy from an ensemble of pulls dominated by rare
  low-work trajectories, so it needs many repeats. The rate and the work are
  reported and no free energy is claimed.

- **Metadynamics from a named collective variable**, rather than PLUMED input
  written by hand. Eight variables, each stating what it does *not* separate
  -- the failure mode of the method is biasing something that does not
  distinguish the states that matter, after which the surface converges and
  describes a different system. Well-tempered by default, and the hill width
  is refused rather than guessed.

  Coordination counts contacts through a switching function rather than a
  step, so it does not break when a ligand rotates. Membrane depth is measured
  against the bilayer's own centre, because a membrane drifts and depth
  against a fixed plane becomes depth against nothing.

- **Walls and funnels.** An unbounded ligand run is refused: biasing a
  ligand's distance pushes it into bulk solvent, where the landscape is flat
  and the bias fills a basin that is effectively infinite. Not wrong so much
  as unfinishable.

- **Restraints, released in stages.** A structure that has just been minimised
  is not at equilibrium, and heating it lets the solute move as well as the
  solvent. Position, distance, angle and torsion restraints hold it while the
  solvent settles, stepped down through equilibration and off before
  production -- a biased production run measures the bias. On a solvated
  peptide, heavy atoms move about a sixth as far restrained as free. The
  methods section reports what was held and how it was let go.

- **Membrane systems.** A protein embedded in a POPC, POPE, DLPC, DLPE, DMPC,
  DOPC or DPPC bilayer, packed by OpenMM so no external tool is needed. The
  orientation is checked rather than assumed: `addMembrane` puts the bilayer
  in the xy plane and a PDB entry is usually in a different frame, so a
  structure can be rotated onto its longest axis, and two refusals guard that
  -- whether there is a longest axis worth rotating onto, and whether the
  result has the hydrophobic belt a bilayer-spanning protein has.

  The barostat is chosen from the topology. An ordinary one scales x, y and z
  together, squeezing a bilayer that should change thickness independently of
  its area, and area per lipid is what membrane simulations are validated
  against: the run completes and is wrong.

- **Water sites.** Most water in a simulation is bulk, but some positions are
  held throughout -- a water wedged between a ligand and a backbone carbonyl,
  bridging a hydrogen bond neither could make alone -- and displacing one
  costs entropy or gains affinity. Clustering positions and reporting
  occupancy is standard; the distinction is not. A cluster occupied in every
  frame is either one molecule that stayed, which has a residence time and is
  a molecule to displace, or a position many waters passed through, which is
  geometry the protein favours. Both are reported, and only waters near the
  solute count: bulk clusters beautifully and means nothing.

- **A diagnosis when a run fails**, read from the state it failed in. Which
  atoms went non-finite tells a wrong ligand parameter from a bilayer packing
  problem from an integration failure, and those need different remedies --
  the message used to advise a smaller timestep for all of them, which cannot
  fix a wrong parameter. Nothing is retried: a rescue that produces a
  trajectory from a broken system is worse than a failure, because the failure
  is visible.

- **An explanation of each step, while it happens.** Molecular dynamics has a
  lot of steps that are obvious once you know them and opaque before that, and
  a pipeline that does all of it silently is faster to use and teaches
  nothing. Fifteen explanations, each saying *why* rather than repeating what
  the step already said, with a citation where there is one worth following.
  On by default; `--no-explain` turns them off. A reference must carry authors
  and a year or be absent, because inventing one to look thorough would be
  worse than having none.

- **Run options in the browser.** The form was built from phase settings only,
  so a top-level setting reached the command line and the config file and not
  the browser -- which was the one interface that could not turn explanations
  on or off. A guard checks that every top-level setting either reaches the
  form or is on a list of exclusions with a reason.

### Changed

- **The settings are grouped by what they decide.** Thirty-six for setup and
  thirty-seven for simulation arrived as one flat list each, in the order they
  happened to be declared: a pH sat beside a dispersion correction, and
  finding the one you wanted meant reading all of them. Each phase now opens
  into named groups that say what they are about, and `--help` reads in the
  same sections -- one grouping declared in the schema and seen twice, rather
  than two that agree until one is edited. A setting added without being
  placed fails a test.

- **A settings block can be written in the browser.** `umbrella`, `steered`
  and `metadynamics` are blocks of several settings, not one value each. They
  reached the form -- the schema declares them -- as single-line text boxes,
  and what was typed arrived as a string no phase could read, so the browser
  was the one interface where enhanced sampling could not be set up at all.
  Each now gets a box you write the block into, one setting per line, with an
  example of the right shape showing until you type.

- **The documentation was reordered around how somebody meets it**, the
  reference pages point at what generates them, and the README leads with what
  can be studied rather than with what the software is not. Two pages
  documented a command that does not exist and an API that was never written;
  both are gone.

### Removed

- **The `gentle` preset.** It dropped the temperature to 100 K along with
  shortening the run, which is not a smoke test but different physics: water
  is ice at 100 K, and a run that survives there says nothing about whether
  the system is stable at 300 K. The smoke campaign script defaulted to it, so
  every campaign was simulating at 100 K -- the case where it mattered most,
  since a campaign exists to find out whether real structures prepare and
  simulate.

### Fixed

- **The banner described a different run from the one about to happen.** It
  reconstructed the settings from `sys.argv`, so a study driven by a config
  file printed the defaults for the step counts, the timestep and the
  temperature while using the config's values -- showing a million production
  steps while running five thousand. A banner is read at a glance and
  believed, which makes that worse than showing nothing.

- **A per-system block replaced the top-level one rather than merging**, so an
  expansion giving each window a block of only its umbrella settings discarded
  everything else the study asked for: a run requesting five thousand
  production steps ran a million, and nothing said so.

- **The umbrella pieces were committed unreachable.** The expansion was called
  by nothing, and after that the recombination was called by nothing -- a
  config with an umbrella block would have been accepted, ignored, and run
  once. The loader expands it, so every route in gets it, and the batch
  explorer recombines once the windows have finished.

- **PLUMED printed its banner three times, interleaved.** Silencing ours did
  not reach it: it writes from C++ straight to the file descriptor, where
  redirecting `sys.stdout` does not go. The descriptor moves to the run's own
  log, so nothing is lost and a worker's output sits beside its results.

- **A hydration shell clustered into a water site.** On ubiquitin the first
  shell chained into one cluster -- forty-eight thousand positions and eight
  hundred and fifty-four distinct waters, reported as a site occupied in every
  frame and described as mostly one molecule. A site now has to be compact,
  and "mostly one molecule" requires that molecule to hold most of the
  observations.

- **A run too short to show residence said it had.** Water on a protein
  surface exchanges on ten to a hundred picoseconds, so a site fully occupied
  through ten of them shows that no water left, not that one is held -- and
  every site in such a run looks the same. Below a nanosecond the finding says
  what the run cannot distinguish.

- **A water analysis failed on a system with no water.** Refusing is right in
  itself and wrong as a phase failure: an implicit-solvent run, or a
  trajectory stripped of solvent to save space, has no water sites and that is
  not an error.

- **An automatic choice was recorded as the user's.** The record said the site
  selection was "given" when the setting was `auto` -- a truthiness check
  reading a value as an absence, so `options.json` claimed a decision was
  somebody's that was not.

- **Two more counts had drifted.** The README said the trajectory is analysed
  "fifteen ways" and the `include` help said "all ten"; there are sixteen
  analyses registered. The help now says which run rather than how many -- ten
  always, water sites where there is water, five more where there is a ligand
  -- and the opening paragraph does not count at all.

- **The metadynamics help named five collective variables where there are
  eight.** It is what the browser shows beside the box, what `--help` prints,
  and what the generated config template carries, so one stale sentence was
  stale in four places. There is a test that fails when a variable is added
  and the sentence is not.

- **The Windows job failed on a test, not on the code.** `ctypes.CDLL(None)`
  asks for the running program's own symbols, which Windows does not have.
  Writing the check portably exposed a real defect: the worker restored the
  file descriptors without flushing the C runtime's buffer first, so whatever
  PLUMED had not flushed arrived in the shared terminal after the redirect was
  undone -- the leak the guard exists to prevent, arriving late.

- **`pip install "fastmdxplora[ligand]"` could not succeed.** The extra named
  `openff-toolkit`, which has no PyPI distribution at all, so pip failed to
  resolve the whole command rather than installing what it could reach. The
  toolkit is out of the extra and named where it can be had: the conda recipe,
  and the error raised at the point of use. A command that cannot work is
  worse than one that installs part of the answer and says what is left.

- **The `plumed` extra had the same defect, and worse.** `openmm-plumed` has
  no PyPI distribution either, and it was absent from the conda recipe -- so
  metadynamics would have failed at the point of use on the primary channel.
  The existing guard missed it because it sat in a list that exempts a package
  from being checked at all.

- **The reference conda recipe carried the previous version too.** It is the
  copy a dependency is added to before the feedstock, so somebody reading it
  to see what this release requires was reading a file that said it was a
  different one. It gets the same check the alias has, against the same source
  of truth.

- **The `fastmdx` alias carried the previous version.** Its version is written
  in a file where the main package takes its own from the git tag, and a
  hand-written version beside a derived one drifts. The release workflow
  refused the tag, which is a check that fires too late to be comfortable, so
  the ordinary test run now checks it against the changelog -- the thing a
  release is cut from.

- **`fastmdx info` called a phase available that could not run.** It reported
  setup and simulation as "available" three lines above OpenMM and PDBFixer as
  "missing" -- "available" meant only that the module imported and had a
  callable `run`, which is true of a phase with nothing to run it on. One
  screen contradicted itself, and the block somebody reads first was the one
  that was wrong. A phase now says what it needs, or that it is ready, or what
  it will not be able to do: setup prepares a protein without the ligand
  stack, and the report is written without a PDF, so neither is reported
  unavailable for wanting them.

- **`fastmdx info` reported two backends where the software reaches for
  eight.** A PyPI install showed OpenMM and PDBFixer present and said nothing
  about the OpenFF toolkit, which a protein-ligand setup needs and which pip
  cannot install -- so somebody reading it would conclude their install was
  complete and find out otherwise three phases later. Every backend is listed
  now, grouped by what it is for, with a command that works for each. A
  backend that is installed and will not load is told apart from one that is
  absent, because they need different remedies -- and because importing
  WeasyPrint without Pango raises from the dynamic loader rather than as an
  ImportError, which crashed the command outright.


## [2.3.0] — 2026-08-05

This release is about knowing how far to trust a number.

Ten analyses were checked against the method each cites -- a paper, a
reference implementation, or the contract of the library beneath -- and eight
defects were found. Four of them change published numbers. The pattern behind
most of them was the same: software answering where the honest response is
that the question cannot be answered from what was given, and this release
teaches it to say so instead.

Protein-ligand interactions are typed rather than counted, with the chemistry
resolved before any geometry is measured and the route recorded. An occupancy
now carries the observation behind it. The report writes a methods paragraph
against the checklists journals apply, and a convergence assessment that says
what a run cannot support. The browser interface was rebuilt around a single
page that offers every setting the schema declares, and the command line now
does the same.


### Added
- **The report as a PDF**, alongside the Markdown. A Markdown file renders
  differently in every viewer and cannot be printed with the figures where the
  text put them. Needs the `pdf` extra on PyPI, where WeasyPrint's system
  libraries have to be found separately; the conda-forge package brings its
  own. Where they are absent the run says so and writes the other formats.

- **A methods section written against the published checklists.** A methods
  paragraph for a molecular dynamics study has to state a particular list of
  things, and that list is published -- in the Journal of Chemical Information
  and Modeling's reporting guidelines and in Communications Biology's
  reproducibility checklist. Every value was already recorded; what was
  missing was the assembly. Steps are given as time, a missing random seed is
  reported as missing, and anything the run did not record is named rather
  than filled in with what is usual.

- **A convergence assessment**, which says how much independent information a
  trajectory holds. Consecutive frames are nearly the same structure, so an
  error bar computed over them is too small by the square root of the
  correlation time -- measured at four and a half times on real data. Where a
  run is too short to measure its own correlation, the section says so rather
  than reporting the independence it merely failed to rule out.

- **A flag for every setting the schema declares.** The command line's option
  table was maintained by hand: twenty-four settings had no flag, and
  fifty-three of the sixty that did carried help text that had fallen behind
  the declaration. Flags, help, types and accepted values are now derived, so
  a flag cannot offer a value the software refuses.

### Changed
- **`contacts` is `pl_contacts`**, beside `pl_hbonds` and `pl_interactions`,
  because it measures protein-ligand contacts. The old name is gone rather
  than aliased: nothing has been released under it, and the alias made the
  orchestrator run the analysis twice into the same directory.

- **What an analysis works out is recorded apart from what it was told.** Both
  reach `options.json`; only the settings reach the report, which had been
  printing two pages of raw atom-index tuples. The findings appear there as a
  sentence each.

- **The banner describes the run rather than the software.** No frame, no
  heading, no list of output formats, no feature badges. What remains is the
  system, where it is going, and the settings for each phase that will run.

- **Settings that never applied are no longer offered.** Six analyses accepted
  a general atom selection and ignored it -- a protein-ligand measure works
  out both sides from the ligand's residue name. A measurement that looks
  restricted and is not is the same defect as a count that looks complete and
  is not.

### Fixed
- The solvated atom count and the pressure the barostat held were computed and
  discarded, so a methods section had to report as unrecorded two things the
  run had printed to the terminal.
- A template failure during solvation reached the user as OpenMM's raw
  message; the explanation was wired to system creation only, which solvation
  reaches first.
- HED, the oxidised dimer of mercaptoethanol, is listed as the crystallisation
  additive it is, beside BME which it comes from.
- The analysis manifest is written after `compute` as well as before it, so
  what an analysis learns about its own run is no longer thrown away.

- **What version 1 measured and this did not.** Every analysis was compared
  against its version 1 counterpart, option by option. Most differences were
  the same setting renamed -- ``atoms`` is ``selection``, ``beta_const`` is
  ``beta``, ``linkage_method`` is ``linkage`` -- but six were real.

  Omega dihedrals are measured again, with an ``angles`` option choosing which
  torsions to compute. Omega is the peptide bond itself, near 180 degrees in
  almost every residue, and the exceptions are the finding: a cis bond, most
  often before a proline.

  MDS is offered again beside PCA, t-SNE and UMAP. It answers a different
  question -- PCA finds the directions of largest variance in the coordinates,
  MDS an arrangement preserving the distances between frames, and that
  distance is RMSD.

  Hydrogen bonds take ``distance_cutoff``, ``angle_cutoff``, ``sidechain_only``
  and ``exclude_water``. The two cutoffs were not settable at all, and were
  written in two places, so a setting reaching only one would have left the
  per-frame count disagreeing with the bonds it counted.

  Clustering takes ``random_state`` and ``n_init``. The seed was fixed at 42
  inside a function, which made every run agree with every other and hid the
  question: k-means finds a local optimum, so a clustering that survives a
  change of seed is a finding and one that does not is an artefact of where
  the algorithm started.

  Not adopted: version 1 could shell out to an external ``mkdssp`` binary for
  secondary structure. MDTraj's implementation is used instead, because a
  system package is a poor dependency for an analysis that already works.

- **Protein-ligand interactions, typed.** Counting contacts says how much of
  the protein a ligand touches; this says what is holding it -- a salt bridge
  a charge change would destroy, a hydrophobic packing that tolerates one.
  Eight interaction types, each implemented against a published criterion
  named in its own docstring.

  The chemistry is resolved before the geometry is measured, and how it was
  resolved is recorded: the run's own setup phase, a supplied SDF, the
  Chemical Component Dictionary, or inference from the coordinates. Salt
  bridges and pi-cation interactions are refused where the ligand's charge was
  not determined, because they are claims about charge and a charge inferred
  from coordinates is ambiguous more often than not.

  Occupancy carries the observation behind it. A contact present in 450
  consecutive frames and one present in 450 alternating frames are both fifty
  per cent, and only the second has an error bar worth printing. Transitions
  between binding modes are counted always and given as probabilities only
  where enough were seen for a rate to mean anything.

  Where the published criteria disagree, the disagreement is recorded rather
  than quietly resolved. PLIP allows a hydrogen bond at 4.1 A and 100 degrees
  where the literature standard is 3.5 and 120, and counts fluorine as a
  halogen bond donor where the sigma-hole literature says organic C-F does
  not. Both of PLIP's choices remain reachable as settings.

**Read this before upgrading a study in progress.** Every analysis was checked
against the method it claims to implement -- a cited paper, a reference
implementation, or the contract of the library underneath. Eight of the ten
were wrong about something, and five of those change numbers a 2.2.0 run
produced: hydrogen-bond counts rise, the Q-value becomes the switching function
its cited paper defines, the radius of gyration becomes mass-weighted as the
documentation always said it was, contacts and hydrogen bonds measure across
the periodic boundary, and secondary-structure residue numbering was shifted
whenever a ligand was present.

Three more stop rather than report something meaningless: dimensionality
reduction on a structure that does not move, secondary structure where nothing
has a backbone, and protein-ligand hydrogen bonds where the ligand's
connectivity is missing. The `v1` analysis profile is gone.

### Changed
- **One page builds a run, and it does everything.** There were two -- one
  starting from a protein, one from a trajectory -- and they were the same
  thing: both wrote a config and ran it, differing only in which phases the
  config named. Built separately, one offered eleven of the eighty-three
  settings that exist and the other offered all of them. The page that
  replaces them asks what you have, what should happen to it, and what you
  want to change, and draws every control from the schema.

  It also takes a config you already have: checked for syntax and for settings
  that do not exist, then run exactly as it stands or opened into the form and
  changed. Opening never writes to it -- a change is saved as a new file,
  because the one on disk may be committed beside a paper.

- **A trajectory you already have is enough to start.** From GROMACS, from
  AMBER, from your own script. Point the browser at the folder, choose what to
  measure, and run it. The simulation does not have to be reproduced here
  first, which is what asking for it excluded.

- **Every field wanting a path can be browsed**, and only files of the kind
  being asked for are listed.

### Fixed
- **The banner describes the run it is printing.** Built from command-line
  flags, a run started with `--config` saw none of them: it announced a
  million production steps for a run that only analysed a trajectory, and the
  default pH for a config that said otherwise.
- **The timeline shows only the stages a run can reach.** An analysis of an
  existing trajectory reaches one of seven, and six greyed out forever reads
  exactly like a run that stalled.
- **The GUI opens on something to do.** `fastmdx gui` passed the working
  directory as an active run, so it opened on the overview of a run that did
  not exist.
- **Results land where you point them.** A results folder given as a path was
  flattened into a folder name, so `/Users/someone/work` became
  `Users_someone_work` inside the launch directory.
- **Clustering declares the methods it runs.** Its docstring named one where
  the code ran two, and its default was filled in from `None` afterwards, so
  nothing reading the signature could say what it would do.

### Removed
- **`--compat v1` and `--analyze-compat v1`.** The profile applied a table of
  analysis options described as version 1's. Three of them were this
  software's own defaults, one named a parameter version 1 does not have, and
  two were neither implementation's: the hydrogen-bond entry multiplied the
  per-frame count by two, and the clustering entry asked for six clusters
  where version 1 falls back to three.

  Neither version 1 nor MDTraj counts a hydrogen bond twice — version 1 takes
  `len(baker_hubbard(frame))`, one row per donor-hydrogen-acceptor triplet —
  so the multiplier modelled nothing. And the clustering entry could not have
  reproduced version 1 at any number, because the two compare frames in
  different spaces.

  Reproducing a published result means running the same method and finding the
  same number. A flag that supplies the number removes the thing being
  checked. State the settings instead: `--scope`, `--selection`, `--stride`,
  and the per-analysis options, all of which `fastmdx analyze --help` lists.

### Fixed
- **The Q-value is measured as the paper it cites defines it.** Best, Hummer &
  Eaton give Q through a switching function: each native contact is judged
  against the distance it had natively, and stops counting gradually rather
  than at a step. A single threshold was applied to every contact instead, so
  one formed at 0.20 nm was held to the same standard as one formed at 0.44 nm.
  On a hairpin coming apart, the threshold reached zero where the published
  measure still read 0.62, and crossed a half at frame 27 where the paper's
  crossed at 89. **Q values will differ from 2.2.0, and for a folding study
  that is the result rather than a detail.** `beta` and `lambda_factor` are
  exposed, at the paper's values.

  One consequence: Q at the reference frame is now slightly under 1 rather
  than exactly 1. That is inherent to a smooth measure, and the paper leaves
  it unnormalised, so rescaling it to 1 would misstate what was measured.
- **Secondary structure leaves out what has no backbone.** DSSP returns a
  column for every residue and marks the ones without a backbone `NA`. Those
  columns were kept, and since `NA` is not in the colour map they were drawn
  as coil; worse, the residue labels were taken from the protein residues
  alone, so the two lists came out different lengths and the numbering fell
  back to counting from zero. **A protein numbered 10 to 15 was relabelled 0
  to 6, with the ligand as the last row.** Scope defaults to protein and
  ligand, so this was the ordinary case for a protein-ligand study.

  Where nothing in the selection has a backbone -- a nucleic acid, a lone
  ligand, a coarse-grained model -- the analysis now says so instead of
  drawing an empty timeline.
- **Protein-ligand hydrogen bonds need the ligand's bonds.** A donor is found
  as a nitrogen or oxygen with a hydrogen bonded to it, so a ligand whose
  connectivity is missing from the topology can only be seen to accept, never
  to donate -- and the count reported one direction under a name promising
  both. The guard that supplied missing bonds fired only when the topology had
  none at all, which a PDB carrying the protein's connectivity but no CONECT
  records for its ligand does not. The analysis now says so instead of
  counting half.
- **Distances honour the periodic box.** Contacts and hydrogen bonds measured
  plain distances whatever the trajectory carried, while the Q-value measured
  with the box on the same frames -- two analyses answering "is this near
  that" differently in one run. A solvated trajectory is not always imaged,
  and a molecule split across the boundary looks far from everything it is
  actually touching: a bound ligand sitting across the wall reported **no
  contacts at all**. Both now use the unit cell when there is one, which
  changes nothing where there is not. `periodic=False` restores the previous
  measurement.
- **The radius of gyration is mass-weighted.** The docstring said it used
  masses from the topology; `mdtraj.compute_rg` weights every atom equally
  unless told otherwise, and when given masses still measures from the
  geometric centre rather than the centre of mass. So each hydrogen counted
  for as much as each carbon, a few per cent from what GROMACS's `gyrate`,
  cpptraj's `radgyr` and a published figure report. **Rg values will differ
  from 2.2.0**, in the direction the documentation already claimed. Pass
  `mass_weighted=False` for the unweighted quantity.
- **Dimensionality reduction says when there is nothing to decompose.** A
  structure that does not move has no variance, and PCA divides each
  component's variance by the total: the ratios came out NaN and the figure
  was labelled `PC 1 (nan%)` over a scatter of coincident points, which looks
  like a result and is not one. The only sign was a numpy warning about
  dividing by zero. All three methods now refuse, since there are no
  neighbourhoods to preserve among points that are all the same point.
- **An atom column is always a number.** `Atom.serial` is supplied by the file
  a topology came from; a trajectory built in memory has none, and `None`
  became NaN in the RMSF and ligand-RMSF atom column. The saved data carried
  the NaN, and the figure cast it to the most negative integer there is and
  used that as an axis label. Where the file gives no serial, the atom's
  position is used.
- **Hydrogen bonds are counted in every frame they occur in.** Baker-Hubbard
  proposes bonds above an occupancy threshold, and only proposed bonds were
  evaluated frame by frame — so a bond present in five per cent of frames
  contributed to none of them, including the frames it was in. The series is
  the number of hydrogen bonds per frame, and it was reporting the number of
  persistent ones. **Counts will be higher than 2.2.0 reported.** Raise
  `candidate_freq` to restrict the series again.
- **`freq` reports what it names.** Its only effect had been deciding which
  bonds were proposed; it now records how many are persistent at that
  threshold, alongside how many were found, in the analysis manifest.
- **An analysis option the software cannot apply stops the run.** Every
  analysis ends its signature with `**kwargs`, which the base class stores and
  nothing reads, so a misspelled setting was accepted, ignored, and the run
  reported success. Asking for `n_clusteres` clustered at the default and said
  nothing about it.
- **`--analyze-dimred-components` had never worked.** The flag became an option
  name by dropping the analysis prefix, which gives `components`, while the
  option is `n_components`. Nothing accepted it, so anyone who set it reduced
  to two components and was told the run succeeded.
- **A default is declared once.** Three phase tables restated ninety values the
  schema also declared, and four lists of accepted values existed in the
  command line, the browser, and beside the code validating them. `DEFAULT_PH`
  had already stopped agreeing: it sat unread in the setup package at 7.0
  after the pH default became 7.4. A default must now also be one of its own
  accepted values, which cannot be stated while the two live apart.

### Added
- **`--cluster-features`**, which states what clustering compares frames in.
  `rmsd` (the default, and what 2.2.0 did) superposes every pair optimally, so
  the distance cannot depend on where the molecule sits. `coordinates`
  superposes each frame onto the first and compares directly, scaled by
  1/sqrt(n_atoms) so a distance is still an RMSD in nm — the cheaper
  approximation, and the space `ward` and k-means were defined in.

  The choice changes the answer more than any parameter here does. Comparing
  coordinates without superposing, as version 1 does, makes the leading
  difference between frames where the molecule drifted and how it turned: on a
  trajectory with a hinge motion and rigid-body drift, it recovers the two
  conformations no better than chance, where pairwise RMSD recovers them
  completely.
- **`--setup-protonation-margin`**, so a setting the software tells you to
  narrow can be reached without editing a config file.
- Every analysis now describes the settings it accepts, read from its own
  constructor and docstring rather than restated anywhere. A setting nobody
  has explained fails a check, so the description cannot fall behind.

## [2.2.0] — 2026-08-03

Protein-ligand systems from a PDB identifier alone. A crystal structure
carries the ligand you care about alongside the buffer that kept the protein
soluble, and a PDB record says which is which only by name. FastMDXplora now
decides, retrieves the chemistry the structure omits, and refuses where the
structure does not determine the answer.

### Added
- **Automatic protein-ligand preparation.** `--setup-heterogens auto` inspects
  the structure, decides what each non-standard residue means, retrieves the
  chemistry for anything worth simulating, and prepares it. A bound ligand no
  longer has to be extracted and rebuilt by hand.
- **Ligand chemistry from the Protein Data Bank.** A PDB record carries no bond
  orders, formal charges, or hydrogens, and a force field needs all three.
  These are retrieved from RCSB at the crystallographic pose, completed with
  hydrogens, and cached, so a run that worked once works again offline.
- **Protonation decided in the complex.** A ligand's pKa in a binding site is a
  property of the complex, not of the molecule: a buried acid can sit several
  units from its solution value. PROPKA is asked about the bound state, in a
  structure repaired first so the electrostatics are those of the system that
  will be simulated. States decisively away from the pH are adopted and
  reported with their environment shift; poised ones are refused.
- **Several ligands, cofactors, or copies** may be parameterized together.
  Each is placed and clash-checked against everything already present, since
  two ligands can overlap each other as readily as they can the protein.
- **`--setup-heterogens`** with `auto` (the default), `drop`, and `keep`.

### Changed
- **The default force field is now chosen for you, and it has changed.**
  `forcefield` defaults to `auto`, which resolves to `amber-openff`: the
  ff14SB protein model with TIP3P water and the OpenFF Sage small-molecule
  force field. Previously the default was CHARMM36. **Runs that relied on the
  default will produce different numbers from this release onward.** Name
  `charmm36` explicitly to keep it.

  `auto` resolves to one stack whatever the structure contains, deliberately.
  Choosing per-system would give an apo run and its holo partner different
  protein force fields, and the comparison between them is usually the point.
  CHARMM36 remains protein-only here because its native small-molecule
  partner is CGenFF; pairing it with OpenFF would be an unvalidated mixture.
- **`heterogens` now defaults to `auto`.** Previously every non-standard
  residue was discarded. **A run that prepared an apo protein from a holo
  structure will now prepare the complex, or stop and say why.** Pass
  `--setup-heterogens drop` for the old behaviour.

  What decided it is not that `auto` is convenient. Under `drop`, rhodopsin
  prepares as opsin, haemoglobin as globin, and streptavidin without its
  biotin — each completing in silence and reading like an answer to the
  question that was asked. Across thirty ordinary structures `auto` now
  prepares the ligand in twelve, matches `drop` in eight, and stops in ten,
  every stop naming what the structure left undetermined. None fails without a
  reason.
- **The default pH is physiological.** `ph` moves from 7.0 to 7.4: blood is
  7.4, and a protein studied without a stated reason otherwise is studied
  there. Cytosol sits near 7.2 and a lysosome near 4.7, so a
  compartment-specific study should say which. **Titratable groups near the
  old value may settle differently.**
- **`protonation_margin` is now a setting.** How close a ligand's pKa may come
  to the pH before setup stops rather than choose. The default of one unit is
  about the uncertainty of the pKa calculation itself, so the band marks where
  the answer is unresolved rather than merely close; narrowing it is for a
  ligand whose protonation is already known.
- **Centre-of-mass motion is removed by default**, matching OpenMM's own
  default. The previous setting let the system drift as a whole.
- **Ambiguity is refused rather than resolved.** Where a structure does not
  determine what should be simulated, setup stops and says what must be
  decided: a covalently bonded adduct, an unidentified component, a cofactor
  needing parameters a small-molecule force field cannot supply, alternate
  conformations at indistinguishable occupancy, a metal coordinated in some
  copies and not others, or a sugar that may be a glycosylation site, a
  substrate, or a cryoprotectant. Producing a plausible trajectory from a
  guess is worse than producing none.
- Removing a heterogen is announced. A bound ligand and a buffer molecule are
  indistinguishable in a PDB file, and both used to be discarded silently, so
  a run could be apo while reading as holo.

### Fixed
- **A ligand is parameterized in the charge state the pocket implies.** The pKa
  settled in the complex was computed, logged, and then discarded: the file
  handed to the small-molecule force field carried whatever protonation the
  reference chemistry held. Retinoic acid was simulated as a neutral acid and
  4-hydroxytamoxifen as a neutral amine, in both cases losing the charge that
  binds them. Benzamidine revealed it only by crashing, on a stereocentre the
  amidinium it should have been does not have.
- **An amidine is no longer read as an amine.** Its cation is delocalised and
  forms on the sp2 nitrogen; built on the sp3 one it is a different molecule.
  Benzamidine is the ligand of half the trypsin structures in the PDB.
- **Each ionizable group is settled on its own pKa.** One answer for the whole
  ligand forced an amino acid onto one side rather than building the
  zwitterion it is at pH 7.4.
- **A pyridine-type nitrogen is read.** Quinazolines, pteridines and purines
  were silently untitratable.
- **A glycan is identified by what it is bonded to.** A LINK to an asparagine,
  serine or threonine says a sugar is a glycosylation site rather than leaving
  the question open; those are dropped and the protein prepared without them.
  A sugar bonded only to other sugars, as in lysozyme's substrate, still is a
  question.
- **A nucleotide chelating a magnesium is not a covalent adduct.** Both ends of
  a LINK record were marked bonded, so ATP and GTP complexes — among the most
  common structures there are — refused as though bound to the protein.
- **A group the pKa calculation reports but the molecule does not carry no
  longer stops a run.** Folate's N10 lies between a methylene and an aromatic
  ring; read as an aliphatic secondary amine, it was given that class's model
  pKa of 10.0, when an aniline is nearer 4.6.
- **A coordinated ion is prepared, not refused.** Connectivity records name
  coordination and covalency alike, and one tying an ion to its surroundings
  made it unmatchable against a force field whose ion templates allow no
  external bonds.
- **A residue removed as a heterogen is not rebuilt.** It remained in the
  deposited sequence, so the gap it left was read as unresolved polymer and
  scheduled for reconstruction from a template that no longer existed.
- **Setup artifacts are not nested inside a second setup directory.**
- **A failed phase reports failure.** Setup swallowed any failure resolving its
  input and returned success, so a mistyped PDB identifier produced an empty
  directory and exit code 0. An absent optional backend still degrades
  gracefully, because choosing not to install OpenMM is a choice rather than a
  failure.
- Single-phase commands report why they failed; only `explore` did.
- The run summary reflects the run. Options were read under their `explore`
  spelling only, so `fastmdx setup --ph 6.5` displayed the default instead,
  for all fifteen of them.
- `scipy` and `pillow` are declared rather than arriving through
  `scikit-learn` and `python-pptx`. A test now compares what the source
  imports against what is declared.
- `netcdf4` and `umap-learn` become optional extras, matching their guarded
  imports.

### Known limitations
- A coordinated metal ion kept by `--setup-heterogens auto` can fail the
  ligand clash check: a zinc sits about 2 A from its donor atom and closer to
  that residue's hydrogens, well inside the 1.5 A threshold. Lower
  `ligand_clash_threshold_nm`, or exclude the metal.
- Hydrogens added to a retrieved ligand are placed from its own geometry,
  without reference to the surrounding protein, so a tight pocket can produce
  an apparent clash.
- No named force field loads nucleic acid parameters, so DNA and RNA cannot
  be prepared.
- Non-standard residues such as modified cysteines are treated as components
  rather than being replaced with their standard equivalents.

### Packaging
- Available from conda-forge: `conda install -c conda-forge fastmdxplora`,
  including the small-molecule stack, so protein-ligand preparation works from
  a single install command.
- The conda recipe uses the v1 format.

## [2.1.0] — 2026-08-01

A graphical interface, publication-ready figures, and Python 3.13 support.
An exploration can now be designed, launched, watched, and reviewed from a
browser, and the figures it produces are drawn for print.

### Added
- **Graphical interface.** `fastmdx gui` opens a local browser interface with
  sections for building an exploration, starting it, watching it run, viewing
  the structure and trajectory, browsing analyses, and reaching the report.
- **Config files from the GUI.** The builder can save its selection as a
  FastMDXplora `.yml` file instead of starting a run, so an exploration
  designed in the browser can be submitted anywhere, including on a cluster
  where the GUI cannot run. The GUI guide documents the rsync pattern for
  watching a cluster job from a workstation.
- **Live telemetry.** A dependency-free localhost server that watches an
  output directory while an exploration is in progress: phase progress, live
  trajectory frames, an interactive 3D molecular viewer with playback, and
  per-analysis charts. It observes and starts explorations; it does not
  reimplement any phase science.
- **Report content in the GUI.** Summary cards, per-phase progress including
  phases that did not run, trajectory statistics with means and standard
  deviations, categorised analysis sections, and quick-action links. These are
  computed once and shown identically in the browser and in the report.
- **`v1` analysis compatibility profile** (`--compat v1`): reproduces the
  scope, selection, stride, analysis set, and per-analysis options of the
  published BPTI case study from FastMDXplora version 1.
- **PDB smoke campaign** (`scripts/run_pdb_smoke_campaign.py`) for exercising
  the pipeline across many structures.
- **Report additions:** region highlights and a single-figure run summary.
- **Python 3.13 support** across the whole supported range (3.9 to 3.13).
- **Documentation:** a beginner's guide, a CLI reference, a GUI guide, a
  production-run guide, region-highlight and smoke-campaign pages, and a
  substantially expanded installation guide.

### Changed
- **Publication-ready figures.** The palette is now Okabe-Ito, which stays
  distinguishable under common colour vision deficiencies and in greyscale;
  the previous palette's red and green converged in both. Axes are closed with
  inward major and minor ticks, and tick density adapts to each panel's
  physical size, so long trajectories no longer crowd their axes. Legends get
  a translucent backing and headroom so they stay readable over dense data.
- **One interface module.** All user-interface code now lives in
  `fastmdxplora.gui`: the localhost server, the browser application and its
  assets, and the static dashboard written into a report. Both surfaces share
  one set of design tokens and display the same figures.
- **Explorer nomenclature throughout.** An exploration is started rather than a
  job launched: `Start Exploration` in the interface, `/api/explore/*`
  endpoints, `fastmdxplora.gui.exploration` in the Python API, and exploration
  wording in the terminal.
- **Each analysis has its own section.** Sections used to be merged when they
  held three figures or fewer, so an analysis appeared under its own name or a
  catch-all depending on how many plots that run produced.
- The startup banner is one left-aligned block; `info` carries the version,
  authors, DOI, phase availability, and backend status.
- CI runs on Python 3.9 through 3.13 across Linux, macOS, and Windows, with
  actions updated to Node 24 compatible versions.
- `STRUCTURE.md` rewritten to match the current tree.

### Fixed
- Simulation robustness, with clearer diagnostics when an integration step
  produces a NaN.
- Batch early-stop behaviour when an exploration fails.
- Report-only invocation and phase validation.
- Windows: path comparison, server port reuse, and platform-specific commands.
- The CLI degrades cleanly when the chemistry backends are absent rather than
  failing mid-phase.
- The startup banner printed twice, and advertised a GUI address even when no
  GUI was running.
- Figures were listed twice, once for the PNG and once for the SVG of the same
  plot.
- CLI tests asserted the exit code of a machine without OpenMM, so they passed
  in CI and failed on a working install.
- Documentation examples are covered by drift tests so they cannot go stale.

### Removed
- The bundled installer and repository doctor. Installation now follows
  standard routes: pip for analysis and reporting, pip plus conda-forge for the
  full chemistry stack, or a clone with the bundled `environment.yml`.
- The `dashboard` subcommand; `fastmdx gui --output DIR` opens the same
  interface pointed at an existing run.
- The curated chart pipeline, which redrew 17 figures in a second style that
  nothing displayed once both surfaces settled on the analysis figures.
- The live pressure metric. OpenMM's `StateDataReporter` cannot supply it, so
  the card could only ever read zero; the barostat setpoint remains in the run
  summary.
- `driftmd_workbench`, a separate package that duplicated the analysis and
  report pipeline without using it.

## [2.0.0] — 2026-05-25

**FastMDXplora** — Fully Automated SysTem for Molecular Dynamics eXploration.
A single command takes a structure (and optional bound ligand) from input to
publication-quality deliverable across four phases: setup, simulation
(including enhanced sampling), analysis (protein and protein-ligand), and
reporting.

### Packaging
- Canonical package: **`fastmdxplora`** (`import fastmdxplora`). The CLI
  command is **`fastmdx`**.
- `fastmdx` remains available on PyPI as a short alias that installs and
  re-exports `fastmdxplora`.

### Features
- End-to-end MD orchestration across four phases (setup, simulation, analysis, report).
- Named force-field selector; OpenFF ligand/cofactor parameterization with a setup-time pose clash check.
- Protein-ligand analyses: ligand pose RMSD, protein-ligand contacts + binding-site fingerprint, protein-ligand H-bonds, ligand RMSF — auto-detected for complexes.
- Analysis scope (`solute`/`protein`/`ligand`/`all`) keeping analyses off solvent.
- PLUMED enhanced sampling on the production stage (`--simulate-plumed-script`).
- Cross-platform CI (Linux/macOS/Windows); parallel batch execution and cross-run comparison.

## [0.3.0] — 2026-05-25

Enhanced sampling. FastMDXplora can now drive PLUMED collective-variable
biasing (metadynamics, umbrella sampling, steered MD, …) on the production
stage of a run, with equilibration left unbiased per standard protocol.

### Added
- **PLUMED enhanced sampling** (optional): supply a PLUMED script via `simulation.plumed` (config: `{enabled: true, script: "<inline or path to .dat>"}`) or `--simulate-plumed-script PATH` (CLI) to add collective-variable biasing — metadynamics, umbrella sampling, steered MD, etc. — to the **production** stage. Equilibration (NVT/NPT) runs unbiased, matching standard enhanced-sampling protocol; the biasing force is added just before production and the context reinitialized. PLUMED output files (COLVAR, HILLS, …) are redirected into the run's output directory, and the resolved script is saved as `plumed.dat` for reproducibility. Requires the `plumed` extra (`openmm-plumed`, installed via `conda install -c conda-forge openmm-plumed`); absent, enabling PLUMED raises a clear, actionable error.

### Changed
- Renamed the `test_md_parity.py` test module to `test_md_engine_controls.py` to match its content (MD engine controls). Trimmed the README (removed the Status and Project-family sections).

## [0.2.0] — 2026-05-25

End-to-end protein-ligand molecular dynamics. FastMDXplora can now set up,
simulate, and analyze a protein-ligand complex from a feasible bound pose:
named force fields with an OpenFF small-molecule path, a setup-time pose
sanity check, and the standard protein-ligand analysis suite, all detected
and wired automatically.

### Added
- **Protein-ligand analyses** (run automatically when a ligand is detected; `include`/`exclude` apply): in addition to ligand pose RMSD, three more commonly-reported analyses now run on protein-ligand complexes:
  - `contacts` — protein-ligand contacts, reported two ways: a per-frame count of protein residues within a cutoff (default 0.4 nm) of the ligand (`contacts.dat`), and a per-residue contact-frequency "interaction fingerprint" identifying the binding-site residues (`contacts_per_residue.csv`, also shown as the figure)
  - `pl_hbonds` — hydrogen bonds formed specifically between protein and ligand (per frame), distinct from the general intra-solute `hbonds` analysis
  - `ligand_rmsf` — per-ligand-atom fluctuation after protein alignment: the ligand's internal flexibility in the pocket
- **Ligand pose RMSD** analysis (`ligand_rmsd`): the headline protein-ligand stability metric. Each frame is rigidly aligned onto the reference using the protein (Cα by default), then RMSD is measured on the ligand atoms of the aligned coordinates — i.e. how far the ligand has moved *relative to the protein frame*, which tells you whether it holds its binding pose or drifts/unbinds. This is distinct from the standard RMSD (which aligns and measures on the same atoms). It runs automatically when a ligand is detected (from `resolved_forcefield.ligand` in the setup manifest) and is skipped for protein-only runs; `include`/`exclude` still apply. Ligand-only analyses are marked with a `requires_ligand` flag on the analysis class, and the orchestrator supplies the detected ligand residue name automatically
- **Analysis scope** (`analysis.scope` / `--analyze-scope`): a single setting controls which atoms analyses operate on — `solute` (protein + ligand, the default), `protein`, `ligand`, or `all`. It resolves to a default atom selection applied to analyses that don't set their own (the solvent-blind ones: Rg, SASA, secondary structure, Q-value, hydrogen bonds), so they no longer run on solvent/ions by accident. Analyses with a meaningful own default (the Cα-based RMSD, RMSF, clustering, dimensionality reduction) keep it. An explicit per-analysis or orchestrator-wide `selection` still overrides the scope. When a ligand is present (detected from `resolved_forcefield.ligand` in the setup manifest), `solute` and `ligand` scopes include it automatically by residue name
- **Ligand / cofactor parameterization** (protein-ligand systems): supply a small-molecule ligand as an SDF or MOL2 file via `setup.ligand` (config) or `--setup-ligand` (CLI), parameterized with an OpenFF small-molecule force field through `openmmforcefields`' `SystemGenerator`. Selected with the ligand-capable `amber-openff` named force field (AMBER ff14SB protein + TIP3P water + OpenFF Sage 2.2.1 for the ligand). Net charge is inferred from the SDF formal charges unless set explicitly via `ligand_net_charge`; the ligand residue name (`ligand_name`, default `LIG`) and small-molecule force field (`ligand_forcefield`, e.g. `openff-2.2.1` or `gaff-2.2.20`) are configurable. The supplied ligand coordinates must be a feasible bound pose (from a co-crystal structure or docking); a setup-time clash check (`check_ligand_clashes`, `ligand_clash_threshold_nm`) fails with a clear message if the pose severely overlaps the protein, rather than letting it surface as a divergent simulation later. Incoherent combinations are rejected early with clear errors (a ligand with a non-ligand-capable force field, or with a raw XML list). The resolved ligand parameterization is recorded under `resolved_forcefield.ligand` in `setup_parameters.json`. Requires the `ligand` extra (`pip install 'fastmdxplora[ligand]'`); absent, the phase degrades with an actionable install message. Ligand input is list-shaped in config for future multi-ligand support; single-ligand parameterization is implemented now
- **Named force-field selector**: pick a force field by a short, documented name via `setup.forcefield` (config) or `--setup-forcefield` (CLI) — `charmm36` (default), `amber14`, `amber-fb15`, or `amber-openff` (ligand-capable) — instead of listing raw OpenMM XML filenames. Each name resolves to the correct protein/water XML set and default water model through a single registry (`setup/forcefields.py`). The raw `force_field` XML list remains as a power-user escape hatch; specifying both a named selector and a raw list is rejected with a clear error, as is an unknown force-field name (the message lists valid choices). The resolved force field (actual XMLs + water model) is recorded under `resolved_forcefield` in `setup_parameters.json` for reproducibility, regardless of which form the user chose

### Fixed
- The ligand residue in the prepared/solvated topology is now named with the configured ligand name (default `LIG`) instead of OpenFF's default `UNK`. Previously the written `topology.pdb` labelled the ligand `UNK` while the manifest recorded `LIG`, so resname-based selection silently failed — ligand-aware analyses found no ligand atoms, and the `solute`/`ligand` analysis scopes silently excluded the ligand. The name is now set on both the ligand topology and the merged topology so it survives `Modeller.add()` across OpenMM versions
- Clustering on a trajectory with fewer frames than the requested number of clusters now fails with a clear, actionable message ("Clustering needs at least n_clusters=N frames, but the trajectory has only M...") instead of an opaque scikit-learn internals error. k-means and hierarchical clustering are guarded; DBSCAN (which doesn't take a cluster count) is unaffected
- Analyses that operate on all atoms by default (Rg, SASA, secondary structure, Q-value, hydrogen bonds) now slice the trajectory to the resolved scope/selection *before* computing, rather than processing the full solvated system. Previously several of these passed the whole trajectory straight to the underlying calculation regardless of the selection — so on a solvated complex the Q-value analysis enumerated residue pairs across ~10k water residues (tens of millions of pairs) and effectively hung, and Rg/SASA were computed over water. With the new `solute` default scope and per-analysis slicing they operate on protein (+ ligand) only — a correctness fix for any solvated run and a large speedup

## [0.1.0] — 2026-05-XX

Initial claim-staking release. Establishes the project-level orchestrator
scaffolding, the four-phase API (setup, simulation, analysis, report), and
the `fastmdx` CLI.

### Added
- **Robust auto platform selection**: when `platform=auto`, the simulation runner now verifies a GPU platform (CUDA/OpenCL) can actually create a Context before committing to it, and falls back to the next candidate (ultimately CPU) if not — instead of selecting a *registered-but-unusable* platform that then fails at Context construction with a confusing error. An explicit `platform=CUDA`/`OpenCL` request is still honored as-is (the user sees the real error if their choice is broken)
- **Clear periodic-box / cutoff guard**: `prepare_system` now raises an actionable error when the nonbonded cutoff exceeds half the smallest periodic box dimension (instead of OpenMM's cryptic `NonbondedForce` message), naming the cutoff, the box, and how to fix it (increase `solvent_padding_nm` or decrease `nonbonded_cutoff_nm`)
- **`environment.yml` + git install path** — clone the repo and `mamba env create -f environment.yml || conda env create -f environment.yml` then `pip install .` to get all four phases (the OpenMM/PDBFixer chemistry stack from conda-forge) without waiting on the conda-forge package. Plain `pip install fastmdxplora` still gives the analysis + report phases on their own

### Fixed
- **Parallel execution on Windows**: spawned worker processes now reconfigure their stdout/stderr to UTF-8 (as the CLI entry point does). Previously, because workers are spawned (not forked) on Windows and bypass the CLI entry, their streams stayed on the platform codec (cp1252) and crashed with `UnicodeEncodeError` the moment the presenter printed a status glyph (✓, ▸) — so every run in `mode: parallel` failed on Windows while sequential mode succeeded
- **Headless plotting**: the analysis package now forces matplotlib's non-interactive `Agg` backend before pyplot is imported (respecting an explicit `MPLBACKEND`). Previously the backend was only forced off-Windows with no `DISPLAY`, so analyses crashed on headless machines that didn't match that gate (notably headless Windows CI) with "Can't find a usable init.tcl". FastMDXplora always writes figures to files, so a non-interactive backend is always correct
- **Cross-platform paths in reports/manifests**: figure links in the Markdown report, zip archive entry names, and the relative artifact paths recorded in manifests now use forward slashes (`as_posix()`) on every OS. Previously, on Windows these were emitted with backslashes, breaking Markdown/HTML image links and producing non-portable manifests
- **UTF-8 file/stream encoding everywhere**: all text written by FastMDXplora (reports, comparison markdown, config templates, manifests, PDB/XML artifacts) now specifies `encoding="utf-8"` explicitly, and the CLI reconfigures stdout/stderr to UTF-8 at entry. Previously, on a machine whose default locale encoding was ASCII, writing the comparison report's `→` or the config template's `—` (or printing the banner) raised `UnicodeEncodeError`
- **FastMDXplora orchestrator class** (`fastmdxplora.FastMDXplora`) — project-level coordinator following a seven-phase orchestration pattern (Aina & Kwan, JCC 2026)
- **Four phases** under `fastmdxplora.setup`, `.simulation`, `.analysis`, `.report` — each with a `run(orchestrator, output_dir, **options)` entry point and a structured parameters manifest
- **`fastmdx` CLI** with subcommands `explore` (canonical), `xplore` (X-themed alias), `setup`, `simulate`, `analyze`, `report`, `info`, plus `--version` and `--cite` flags
- **Report phase artifacts**: Markdown study report, .pptx slide deck, self-contained .zip project bundle
- **YAML configuration files**: a single config captures an entire study — input is given as a canonical `systems:` list (always a list, even for one system), plus phase selection and all per-phase options; drives both the CLI (`--config` / `-c`) and the Python API (`FastMDXplora(config=...).explore()`); `fastmdx init-config` writes a fully-commented template; strict schema validation rejects typos with did-you-mean suggestions; command-line flags override file values; every run writes a re-runnable `resolved_config.yml` for reproducibility
- **Full MD engine controls**: integrator selection (`langevin_middle`, `langevin`, `brownian`, `verlet`, `variable_langevin`, `variable_verlet`); pressure in either `pressure_bar` or `pressure_atm` (auto-converted); GPU `device_index` selection; `checkpoint_interval_steps` writing a restart-ready `.chk`; `ForceField.createSystem` pass-throughs (`nonbonded_method`, `ewald_error_tolerance`, `use_switching_function`, `switch_distance_nm`, `dispersion_correction`, `remove_cm_motion`); and `fixed_pdb` to skip PDBFixer when a prepared structure is supplied
- **Many-system & parameter-sweep mode**: the `systems:` list can hold several systems, and an optional `sweep:` of parameter axes (dotted `phase.option` keys) runs the full cross-product (systems × sweep), each as a complete self-contained study. One run writes the flat output layout; multiple runs go in `runs/<id>/` indexed by a top-level `batch_manifest.json`. Per-system option overrides and swept values merge with correct precedence (base < per-system < sweep); typo'd sweep axes are rejected with the valid-option list. An optional `execution:` block runs studies in parallel (process pool) with round-robin GPU device pinning (one run per device)
- **Cross-run comparison report**: after a multi-run study, a `comparison/` report is built automatically at the batch root — per-frame **overlays** (RMSD, Rg, Q-value, total SASA across all runs on one axes), **trend** plots of each run's summary scalar against the swept parameter, a `comparison_summary.csv`, and a written `comparison_report.md` with a quantitative takeaway per property. Degrades gracefully (errored runs / missing analyses skipped); disable with `report: { comparison: false }`; (re)build via `FastMDXplora(...).compare()` (optionally `compare(output_dir=…)` for a batch that finished earlier)
- **Dry-run / plan-only mode**: `fastmdx explore --config … --dry-run` (or `explore(dry_run=True)`) prints every run, its system, swept values, target output directory, and the phases that would execute — then exits without running anything or writing to disk
- **Uniform return shape**: `FastMDXplora.explore()` always returns a `list[RunResult]` — a single study is a list of one, a sweep is a list of many. Each `RunResult` carries `run_id`, `system`, `status`, `output_dir`, `sweep_values`, and its per-phase `PhaseResult` list in `.phases` (with a `.phase(name)` lookup helper). The single user-facing entry point is always `FastMDXplora`; the batch machinery underneath is private
- **Reproducibility manifest** (`manifest.json`) written at the project root summarizing phases executed, parameters, and DOI. (It recorded this software's own version and not the versions of the libraries underneath, which is what 2.5.3 corrects.)
- **Datasets namespace** (`fastmdxplora.datasets`) with a TrpCage placeholder
- **CI**: matrix tests on ubuntu/macos/windows × Python 3.9–3.12 (GitHub Actions)
- **PyPI**: dual-name publishing — `fastmdxplora` is the primary package, `fastmdx` is a thin alias that depends on it

### Notes
- The analysis and report phases are self-contained (no heavy runtime dependencies); the setup and simulation phases require OpenMM + PDBFixer.
