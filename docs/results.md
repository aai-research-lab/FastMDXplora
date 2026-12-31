# Reading the results

A finished run is a directory, not a number. This page is the map: what is in
it, what to open first, and how to tell a determined value from something the run
could not support.

---

## What a run leaves behind

```
runs/study/
├── setup/                  prepared and solvated structures, and what was decided
├── simulation/             the trajectory, the energy log, the settings used
├── analysis/               one directory per analysis
├── report/                 the written report, slides, dashboard, bundle
├── manifest.json           what happened
├── resolved_config.yml     what was asked for
└── fastmdxplora.log        the full audit trail
```

Three records answer three different questions, and it is worth telling them
apart:

| | |
|---|---|
| `resolved_config.yml` | **What was asked for.** A valid Config carrying every setting the run used, defaults included. Give it back to `fastmdx explore --config` to run the study again: see [Reproducing a run](config.md#reproducing-a-run) |
| `manifest.json` | **What happened.** Every phase, artifact and refusal, plus the exact software stack the run used: [The FastMDXplora Manifest](manifest.md) |
| `analysis/<name>/options.json` | **What one analysis did.** Its selection, every option including the defaults, the findings, and the format of the file beside it |

**The trajectory holds the solute, not the box.** `simulation.save_selection`
defaults to `not water`, because water is nine tenths of a solvated system and
nine tenths of the file: a 20 ns run of a small protein is about 740 MB with it
and under 80 without. What is saved comes with `trajectory_topology.pdb`, the
topology that matches it, and the whole system stays in `setup/`. Set it to
`all` where the solvent is the subject: the water-site analysis needs it and
says so rather than reporting an empty result.

---

## Open these first

**`report/report.pdf`**: the study written up: a methods paragraph you can
paste into a manuscript, the figures, and a section saying what the run does
and does not support, with the checks it was held to each marked passed,
failed or not judged (and why).

**`analysis/rmsd/rmsd.png`**: the first question about any trajectory: has the
structure equilibrated, or is it still moving?

**`setup/setup_parameters.json`**: what was decided about your structure
before any dynamics ran. Every non-standard residue, every protonation call. If
a result surprises you, the explanation is usually here.

Or open all of it at once:

```bash
fastmdx gui --output runs/study
```

`report/dashboard.html` is the offline equivalent: a self-contained file that
opens in a browser with no server, and travels inside
`report/project_bundle.zip`.

---

## How a number tells you what it is worth

Every analysis reports through the same four registers, and reading them is most
of reading a result.

**A number, plainly.** A mean after equilibration arrives with a standard error and the
number of **independent observations** behind it, not the number of frames,
and with its unit (`unit` in the analysis's `options.json`, as its figure's
axis states it; empty for a count or a fraction).
Saving frames more often makes a file larger without making an estimate
better, so the effective sample count is the figure to read. The correlation
behind it is summed over pairs of lags, so frames that alternate, as a stiff
restraint sampled more slowly than it oscillates makes them, do not read as
independent when something slower moves underneath.

How the error is computed was calibrated on series with a known mean
([pre-registered](https://github.com/aai-research-lab/FastMDXplora/blob/main/preregistration/stopping-calibration.md)),
and three things follow from it. The inefficiency is corrected for being
taken about the sample mean, which makes it read low by about the number of
lags summed over the number of frames. After a start is discarded, the error is
the whole run's, scaled to the frames kept, unless the discard gained at least
twice the independent samples: the start is chosen where the inefficiency of
what remains reads lowest, so an error from what remains reads low with it,
while a real relaxation gains far more than twice. And each error records its
**degrees of freedom** (`degrees_of_freedom`, about the frames over the lags
summed): an error resting on eight of them holds the truth within itself 65%
of the time rather than 68%, and the stopping rule widens it by Student's t
to judge it. Each mean also records the **rules** that judged it (`rules`):
where a mean called determined has none, it was analysed by an earlier
version, whose rules may not have withheld a mean still drifting, and the
Overview, the Analysis page and the Agent say so until it is analysed again.

**A number, with a statement of what it does not support.** A finding carrying
`not_a_measurement` is still reported, because the value is often the best
available, and the note says what is wrong with it. The commonest case: a run
too short against its own correlation time cannot resolve how correlated it is,
so the effective-sample count is an upper bound and the true figure is smaller.
A correlated run is taken to resolve it once it holds 25 independent samples
by its own count: shorter than that, the estimate reads low, from a third of
the truth at five times the inefficiency to nine tenths at 25.

**An error from one run is one within that run.** The correlation time is summed
until the series first appears to forget itself, so a motion the run repeats
only a few times is lost in the noise of that sum and the error read past it is
too small. On synthetic runs of 2,000 frames whose fast noise has a statistical
inefficiency of 10 frames, with a fifth of the variance in one slower mode, the
95% interval of the errors given holds the truth in:

| That mode's correlation time | a 100th of the run | a 50th | a 20th | a 10th | a 5th |
|---|---|---|---|---|---|
| Errors given | 98% | 97% | 84% | 79% | 81% |
| Of those, 95% interval holds | 93% | 90% | 80% | 61% | 49% |

A state the run did not visit, and a relaxation as long as the run, look like an
equilibrated run whatever their size, and no check on one run shows them. One
that reads a run's four slowest motions was registered and counted. It made
errors that miss the truth fewer, and it is not adopted, because it also takes
fair errors from long equilibrations, as an RMSD often shows
(`preregistration/stopping-calibration.md`, the fourth remedy, with the counts
and the decision). So the error is given and what it leaves out is said: runs
from different starts are what test the rest.

**A range instead of a number**, where the run recorded enough to bound a
quantity but not to pin it.

**No number at all**, with the reason. A free energy from a bias that never
converged, a potential of mean force across windows that do not overlap, a
binding free energy from a run that never reached bulk: each is refused by name
rather than reported. A refusal is the most informative thing this software
produces, and it always says what would answer the question.

### Not enough data is a refusal too

A mean over a trajectory is not determined until two things are known about
it: whether the system had stopped changing by the time averaging started, and
how many independent observations the average rests on. Where either is
unresolved, the mean is withheld and the withholding says which condition it
was: `analysis.sampling.correlation_unresolved`,
`analysis.sampling.too_few_frames`, `analysis.sampling.still_drifting` (for
pieces joined, `analysis.sampling.drifting`).

A quantity with the same value in every frame averaged keeps its value and has
no error (`analysis.sampling.no_variance`): there is no spread to put one on. A
contact held throughout is one. A longer run helps only if the quantity goes on
to change, so none is advised; if it should have varied, check what was
selected.

The companion question is how much further the run would have to go, and it has
an answer. An analysis that withholds its mean for want of sampling records it
beside the mean (`shortfall` in its `options.json`: further frames, and
nanoseconds where the run's clock is known). The report's convergence section
gives the figure for the study, the largest of them, rounded up, with what it
would take at the speed the study ran (from `simulation/cost.json`) and the
config that extends the study in place; the Agent is given the same. For any
series:

```python
from fastmdxplora.statistics import sampling_shortfall

print(sampling_shortfall(rmsd_series, target_independent=10, frame_interval_ns=0.01))
# 8.7 independent samples of the 10 needed. At one every 54 frames,
# that is 72 further frames, about 720 ps more.
```

One caveat the function states and this repeats: where the frames in hand are
too few to resolve the correlation time, the shortfall is a **lower bound**, and
it is never less than as long again as the part of the run already averaged,
since the independent samples the run appears to hold are themselves an upper
bound. It is a planning figure. Run at least that much and analyse again.

### Seeing how a series converged

`convergence_of` gives, for one series, what the Analysis page's convergence
view plots, from the same estimators the recorded mean uses, as plain lists
ready for JSON (`None` where a value is withheld or not a number):

```python
from fastmdxplora.statistics import convergence_of

view = convergence_of(rmsd_series, times=times_ns)
view["equilibration"]   # the start summarise chose, its mean and error
view["running_mean"]    # cumulative mean of what was kept, with an error per point
view["blocking"]        # Flyvbjerg-Petersen block averaging, each error with its own uncertainty
view["autocorrelation"] # C(t) to its first zero, and tau_int = (g - 1) / 2
view["histogram"]       # what was kept, and what was discarded, apart
```

The running mean's error at each point is the one the package would record
had the run ended there, from the same start, withheld where it would be
withheld; the last point is the record itself. No plateau of the blocking
curve is named: the first block length every longer one agrees with read the
error low (0.81 to 0.86 of it, at the median, on correlated series), so the
curve is read against the error the package records. Fewer than ten finite
values give a reason and no numbers.

Averages taken on a biased run are corrected back to equilibrium where the bias
allows, and labelled as biased where it does not:
[Averages on a biased run](analyses.md#averages-on-a-biased-run).

---

## Where each kind of result is explained

The detail that changes a number lives with the analysis rather than here, so
there is one place to correct when it changes:

- **What each analysis computes**, and the choices that move it: cutoffs,
  switching functions, alignment sets, atom typing:
  [The FastMDXplora analyses](analyses.md).
- **Protein-ligand interactions**, which carry the most criteria and the most
  ways to disagree with another tool:
  [Protein-ligand interactions](interactions.md).
- **Free energy** from umbrella sampling, metadynamics or steered pulling, and
  the gates each output has to pass:
  [Studies beyond a box of water](studies.md).
- **The file formats themselves.** Each analysis writes its data as `.dat` and
  records in its `options.json` whether that is whitespace with no header or
  comma-separated with one, together with the one-liner that reads it. Read the
  record rather than guessing from the extension.

---

## Comparing runs

A campaign writes `batch_manifest.json` beside the members, a `comparison/`
directory overlaying their series, and `members.json`, which collects what each
member concluded.

```
runs/campaign/
├── batch_manifest.json
├── members.json
├── runs/
│   ├── wild_type/          a complete study directory
│   └── L50A/
└── comparison/
    ├── comparison_report.md
    ├── comparison_summary.csv
    ├── overlay_rmsd.png     also rg, qvalue, sasa where they ran
    └── trend_rmsd.png       only where a numeric sweep axis other than the seed exists
```

Four per-frame quantities are overlaid (RMSD, radius of gyration, the fraction
of native contacts Q, and total SASA) and only where at least two runs
produced them.

Runs are compared on the means their own analyses recorded: over the frames
after equilibration, each with its standard error, and a mean the run said is
not determined is marked as such. The trend plots carry those errors as
bars, and the report calls a difference between the ends of a sweep a trend
only where it is more than twice its error. Where a sweep of seeds
gives several runs at one value, they are repeats of one measurement: the
report and the line of the trend plot take the mean of their means, with an
error from how far apart they lie (or from their own errors where those are
larger), and give none where a run did not determine its mean. `comparison_summary.csv` gives
each mean with its standard error, the frames discarded before it and what it
is over. A run whose analyses recorded no mean is given the mean of every
frame, marked so. The overlays are plotted against time where every run
recorded its saving interval, and against the frame otherwise. Replicas get a section of their own, setting the spread of
their means against the error each run estimated (below), and no trend plot
against their seeds.

`members.json` **distinguishes two things that look identical on disk.**
Members differing only by random seed are repeats of one calculation, so the
spread of their means is the **error** on it, and it is set against the error
each run estimated for itself; where the replicas spread much wider, the
single-run estimate missed correlation its run could not see. On ten 20 ns
replicas of one protein and ligand, the spread was about ten times the error
one run estimated, including in runs whose correlation time was resolved, so
replicas are what determines that error, not a check on it. Replicas'
means are taken from the start they share, found on their frame-by-frame
average, where a relaxation from their one structure shows above the noise
each run alone sees it through; each member's record then says
`start_shared_with_replicas`. Members differing by system, mutation or parameter are different
calculations, so the spread between them is the **result**. The file says which
it decided and why.

---

## What a joined run needs read differently

A trajectory assembled from segments is contiguous in time and is **not** a
single sample path. Reading it as one loses most of it: a join is a small step
change, and equilibration detection is built to find step changes, so on a
ten-segment run it will often discard everything before one of the later joins.

Checked on ten segments drawn from the same distribution with a small shift at
each join:

| | discard | independent samples | mean | error vs truth |
|---|---|---|---|---|
| naive | 2460 of 4000 | 1383 | 10.375 | 18 standard errors |
| join-aware | per segment | 3732 | 10.225 | under 1 |

The naive number is not merely imprecise. It is confidently wrong, with a
standard error on it that says otherwise.

When FastMDXplora loads a joined trajectory, its sidecar supplies the joins;
these follow stride and frame selection. Analyses use them to withhold an
error if the segment means resolve a drift, and the report reads that saved
verdict. Thermodynamic analyses use each energy column's own segment rows.
This additional guard leaves the existing single-series estimate unchanged
when it does not find a drift; full per-segment pooling is available through
`summarise_segments`. Doing that by hand:

```python
from fastmdxplora.analysis.joining import joins_beside
from fastmdxplora.statistics import summarise_segments

pooled, why = summarise_segments(rmsd_series, joins_beside("scaffold-3.dcd"))
```

`joins_beside` returns an empty list for a trajectory that went through in one
piece, so nothing has to branch on whether a run was segmented.

**Drift and scatter are not the same thing.** Segment means that disagree *in
no order* say that the per-segment errors are too small or that the segments sit
at different values, unless chance alone could do it; the mean stands and its
error should be read as a lower bound. Segment means that *climb or fall* say
the system had not equilibrated at the scale of the whole run: that is a refusal,
`analysis.sampling.drifting`, and the remedy is a longer run rather than more
pooling.

With **three or four contributing segments**, the test fits a weighted
straight-line trend against where each segment mean sits in time (the centre
frame of the frames it averages), using each segment mean's own standard
error. The slope must be significant at 0.05 against those errors where the
line's residuals are consistent with them; a jump or unordered offsets can have
a large fitted slope too, so where the residuals are not, the errors do not
judge the slope. The slope must also
be significant against the means' own scatter about an unweighted line
(Student's t on k - 2 degrees of freedom): with one or two residual degrees of
freedom the errors cannot be checked, and offsets between segments larger than
their errors, in no order, were otherwise called a trend in 12% to 40% of runs.
At three segments this asks for a nearly straight line, so a real trend is
called less often than at four (see the counts).
With **five or more segments**, the existing order-permutation test is used.
Fewer than three segments give no drift test. The pooled record and a drift
refusal identify the method in `drift_test`, and a withheld mean's record
saves its refusal's code (`withheld_code`), by which the report and the
Overview tell a mean still drifting from one withheld for other reasons.

Where a line fails its fit check, the short-run test's `drift_p` is the
scatter's alone. A mean of three or four segments not called drifting has not
been shown stationary: its record saves `drift_unseen`, and every page says
beside the mean how large a steady drift the segments tested could miss, in
its own units, first segment to last: worked out when the record is written
for the tested segments' own errors and centres in time (41 times the error
of their pooled mean for three equal pieces, 16 for four, about that for
pieces of unequal length with equal errors, more where their errors differ), times the means' scatter about the line where it exceeds
their errors, or, where fewer than three of its segments
could be tested, that drift between them was not tested. Substantial unexplained scatter still qualifies the
error as a lower bound. See the [method, assumptions and fixed synthetic
checks](short-segment-drift.md) for the formulas and validation counts.

```
equilibrated  mean=10.005 het=0.7   drift_p=0.30   qualified=False
scattered     mean=10.012 het=376   drift_p=0.69   qualified=True
drifting      REFUSED -> analysis.sampling.drifting  (+1.75 first to last)
```

**Every segment has to resolve its own correlation time.** A segment whose
error was withheld holds an upper bound on its independent samples, so a
pooled error built on it is too small (on joined AR(1) runs with g = 200 in
segments of 400 frames it held the truth 21% of the time), and the drift test
cannot be read from it. Where any contributing segment is in that state the
pooled mean is withheld as `analysis.sampling.correlation_unresolved`, after
the drift test has been run on the segments that can be read. The remedy is
longer segments.

One consequence worth knowing: any join offset large enough to fool the
equilibration detector is also large enough to exceed what the per-segment
errors predict, so a genuinely segmented run will usually come back **qualified
rather than clean**. That is the honest outcome, not a defect in the test.

Segmenting a run in the first place is in
[Production runs and GPUs](production.md#long-runs-and-segments).

---

## See also

- **[The FastMDXplora Manifest](manifest.md)**: the record of what happened
- **[The FastMDXplora analyses](analyses.md)**, every analysis, and what changes it
- **[FastMDXplora refusals](refusals.md)**: reading a refusal, by hand or from a program
