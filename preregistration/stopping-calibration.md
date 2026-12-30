# The stopping rule's stated precision: pre-registered

**Written 2026-10-01, before any coverage was computed.** The harness is
`fastmdxplora.validation.stopping_calibration`; this file fixes what it
simulates, what it counts and what is claimed from the counts.

## The question

A study with `simulation.stop_when` runs in pieces and stops at the first
look where each quantity's error is within the target. An error that
happens to be read low at that look is the one reported, so stopping on the
data can bias the stated precision low. Two things are asked: whether a
study that stops reports an error that covers the truth as often as an
error should, and how much stopping on the data changes that relative to
the same estimator at a length fixed in advance.

The series are made with a known true mean, recorded as every analysis
records a per-frame series (`statistics.mean_record`: equilibration
detected, the mean of what follows, its error from the statistical
inefficiency, or the mean withheld with how much longer would give one), and
judged and extended by the rule's own loop
(`simulation.stopping.run_until_known`). Nothing of the rule is
reimplemented. Frames are 10 ps apart.

## The cases

| Case | Series | Runs | Target | First piece | Ceiling | Studies |
|---|---|---|---|---|---|---|
| `fast_one_run` | AR(1), mean 1.0, sd 0.05, phi 0.95 (inefficiency 39 frames) | 1 | ±0.01 | 2 ns | 100 ns | 1000 |
| `fast_three_replicas` | the same | 3 | ±0.01 | 2 ns | 100 ns | 1000 |
| `slow_one_run` | AR(1), mean 1.0, sd 0.05, phi 0.995 (inefficiency 399 frames, 4 ns) | 1 | ±0.01 | 5 ns | 400 ns | 500 |
| `slow_three_replicas` | the same | 3 | ±0.01 | 5 ns | 200 ns | 500 |
| `transient_three_replicas` | the fast series starting 0.15 (3 sd) away, relaxing over 300 frames | 3 | ±0.01 | 2 ns | 100 ns | 1000 |
| `two_states_one_start` | two states at 1.0 and 1.2, each held 2000 frames (20 ns) on average, AR(1) noise sd 0.03, phi 0.95; true mean 1.1; every replica starts in the first state | 3 | ±0.01 | 5 ns | 200 ns | 500 |
| `two_states_drawn_starts` | the same, each replica starting in a state drawn at random | 3 | ±0.01 | 5 ns | 200 ns | 500 |

One run is judged with `independent_starts: not_required`, three as
replicas, as the rule does by default. The ceilings are about ten times
the production the stationary cases need to meet their targets.

Under the rule, the check that withholds a mean whose run does not resolve
its own correlation time is counted on its own: the fast and the slow
series at 1.25, 5, 12.5, 50, 100 and 250 times their inefficiency, 500
series at each, counting how many are said unresolved, how many withheld
for any reason, and how often a mean that is given has the truth within one
and two of its errors.

**Seeds.** Study `i` of case number `c` (the order above, from 0) is made
from `SeedSequence([c, i, 0])`, and its fixed-length comparison from
`SeedSequence([c, i, 1])`. The registered set is `i` from 0 to the number
of studies less one. A held-out set, used only as described below, is the
next block of the same size. The withholding counts use
`SeedSequence([100 + s, i, 100 * multiple])` for series `s`.

## What is counted

Per case: how each study ended (determined as asked, at the ceiling, or
otherwise); the median production per run of those determined; among those
determined, the share whose reported value lies within one and within two
of its reported errors of the truth, the root mean square of
`(value - truth) / error`, and its mean; and the share outside two errors
(a precision stated that the truth does not support). For comparison, the
same estimate from runs of one length fixed in advance, equal to that
median, with the same number of runs.

## What is claimed

- **The stated precision holds** for a case if, among the studies
  determined, the truth lies within one reported error in at least the
  nominal 68.3% less four binomial standard errors, and within two in at
  least 95.4% less four (at 1000 studies, 62.4% and 92.8%; the floors are
  computed from the number counted).
- **The rule is usable** on a stationary case (`fast`, `slow`,
  `transient`) if at least 90% of its studies end determined before the
  ceiling.
- **Stopping on the data** is the difference in coverage between the
  studies and their fixed-length comparisons, reported as found, with no
  threshold.
- **The two-state cases** have no threshold. What is reported is how often
  a study is determined with the truth outside two of its errors: a run
  trapped in one state looks determined, which the rule's documentation
  already says replicas from one structure can test only as far as their
  dynamics carry them apart. Drawn starts are the comparison.
- **The withholding check** is reported as counted. A stationary series of
  50 or more times its inefficiency that is withheld as unresolved is a
  withholding the check should not make, and a series of 1.25 or 5 times
  its inefficiency whose mean is given is one it should have made.

## If a claim fails

Any change to the rule or to the estimator under it is chosen by looking at
the registered set only, and is adopted only if the same claims hold for it
on the held-out set. Both results are reported, the failure first. A claim
that fails is not re-tested on new seeds until it passes.

## Disclosed before registration

Three studies of each case, with indices from 1,000,000 (outside both
sets), were run to check the harness runs and to time it. Their outcomes
and lengths were seen; no coverage was computed. They showed means withheld
as unresolved at 100 ns in replicas of the fast series, and a single run of
the slow series determined at 5 ns. The withholding counts above were added
to this registration because of them, and the cases were not changed.

## Result on the registered set

**Counted 2026-10-01**, as registered: the seven cases at their registered
numbers of studies from index 0, and the withholding count, with the harness
as committed with this file. Every study and every count is in
[`stopping-calibration-registered.json`](stopping-calibration-registered.json).
**No claim holds.**

### The stated precision

| Case | Determined | At the ceiling | Median production | Within 1 error | Within 2 | Floors | Holds | Fixed length, within 1 / 2 |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 0 | 6.6 ns | 42.7% | 70.9% | 62.4%, 92.8% | no | 52.9% / 77.8% (446 given at 6.6 ns) |
| `fast_three_replicas` | 797 of 1000 (79.7%) | 203 | 32.0 ns | 64.4% | 91.6% | 61.7%, 92.5% | no | 69.5% / 94.6% (295 given at 32.0 ns) |
| `slow_one_run` | 497 of 500 (99.4%) | 3 | 23.5 ns | 31.0% | 51.1% | 59.9%, 91.7% | no | 33.6% / 56.6% (152 given at 23.5 ns) |
| `slow_three_replicas` | 168 of 500 (33.6%) | 332 | 150.4 ns | 64.9% | 86.3% | 53.9%, 89.0% | no | 61.3% / 91.4% (93 given at 150.4 ns) |
| `transient_three_replicas` | 748 of 1000 (74.8%) | 252 | 47.7 ns | 48.9% | 79.0% | 61.5%, 92.4% | no | 59.0% / 89.5% (344 given at 47.7 ns) |
| `two_states_one_start` | 37 of 500 (7.4%) | 463 | 20.0 ns | 0.0% | 0.0% | 37.7%, 81.8% | no | 54.4% / 68.4% (57 given at 20.0 ns) |
| `two_states_drawn_starts` | 23 of 500 (4.6%) | 477 | 23.0 ns | 0.0% | 0.0% | 29.4%, 78.1% | no | 52.7% / 69.1% (55 given at 23.0 ns) |

The fixed-length column counts only the comparisons whose mean was given;
the rest were withheld.

- **A single run reports an error about half the size the truth needs.**
  `fast_one_run` stopped at a median of 6.6 ns, 17 times its inefficiency,
  with the truth within one reported error in 42.7% of studies and within
  two in 70.9%. `slow_one_run`: 31.0% and 51.1%. The root mean square of
  `(value - truth) / error`, which is 1 for an honest error, was 2.5 and 5.5.
- **Stopping on the data makes it worse; the estimator under-covers without
  it.** At the median length fixed in advance the same estimator gave 52.9%
  and 77.8% (fast) and 33.6% and 56.6% (slow).
- **Replicas come closest, and the rule is not usable on them.**
  `fast_three_replicas` held within one error (64.4%) and not within two
  (91.6% against 92.5%), and 203 of 1000 studies reached the 100 ns ceiling,
  where the rule is usable only if 90% end determined. `slow_three_replicas`:
  332 of 500 at the ceiling. A study of three replicas is held whenever any
  one of them has its mean withheld, and the check below withholds at random.
- **The transient leaves a bias.** `transient_three_replicas`: 48.9% and
  79.0%, with a mean `(value - truth) / error` of +1.05. The start each run
  discards leaves part of the relaxation in its mean, and three replicas from
  one start carry the same part, so their agreement cannot reveal it. 252 of
  1000 reached the ceiling.
- **Two states.** A study trapped in one state looked determined in 37 of 500
  started together (7.4%) and 23 of 500 with drawn starts (4.6%), and in every
  one of them the truth was outside two errors. The rest reached the ceiling
  with their replicas disagreeing, which is the rule declining as it should.
  Drawn starts lowered the rate little: with two states, all three replicas
  begin in the same one a quarter of the time.

### The check under the rule

| Series | Length (x inefficiency) | Said unresolved | Withheld | Given within 1 / 2 errors |
|---|---|---|---|---|
| fast | 1.25 | 431 of 500 | 442 | 6.9% / 13.8% (58 given) |
| fast | 5 | 337 of 500 | 373 | 30.7% / 52.8% (127 given) |
| fast | 12.5 | 292 of 500 | 293 | 48.3% / 78.7% (207 given) |
| fast | 50 | 194 of 500 | 194 | 55.2% / 85.6% (306 given) |
| fast | 100 | 148 of 500 | 148 | 63.6% / 93.2% (352 given) |
| fast | 250 | 101 of 500 | 101 | 69.7% / 95.2% (399 given) |
| slow | 1.25 | 375 of 500 | 447 | 5.7% / 15.1% (53 given) |
| slow | 5 | 336 of 500 | 367 | 29.3% / 51.1% (133 given) |
| slow | 12.5 | 285 of 500 | 288 | 44.3% / 72.6% (212 given) |
| slow | 50 | 205 of 500 | 205 | 60.0% / 87.5% (295 given) |
| slow | 100 | 150 of 500 | 150 | 70.3% / 94.6% (350 given) |
| slow | 250 | 94 of 500 | 94 | 69.7% / 94.8% (406 given) |

- **Long stationary series are withheld.** At 50 to 250 times its
  inefficiency a series was said unresolved 19% to 41% of the time; none
  should be.
- **Short series are given.** At 1.25 times its inefficiency 11% to 12% of
  means were given, with the truth within their errors 6% to 7% of the time;
  all should be withheld. At 5 times, a quarter to a third were given, and
  29% to 31% of those had the truth within one error.
- Halving a series moves its estimated inefficiency by more than the 15% the
  check allows through noise alone, until the series is far longer than any
  run here. So the check withholds at random, and the means it gives are
  those whose whole-series inefficiency happened to read low against its
  half: the ones whose errors are too small.

### Why, as examined after the count

Examined after the counts, to choose a remedy, on series made from the
registered seeds and from seeds outside both sets. None of this is a
registered claim.

1. **The start discarded is chosen where the error reads small.** Detecting
   equilibration keeps the start that gives the most independent samples,
   which is where the inefficiency of what remains reads lowest. On
   stationary series 25 times their inefficiency (600 series) it discarded a
   start in 43%; the truth was within one and two errors in 68% and 92% with
   no discard, 60% and 86% with it, and 66% and 92% for the mean after the
   discard with the error of the whole run scaled to the frames kept. The
   mean is not what goes wrong; its error is.
2. **The halving check**, as counted above.
3. **The inefficiency reads low by the sample mean's own fluctuation.** An
   autocorrelation taken about the sample mean is low by about `g/N` at every
   lag, and summed over the `M` lags kept that lowers the inefficiency by a
   factor of about `(1 - (2M+1)/N) / (1 - g/N)`.
4. **An error from one run has few degrees of freedom**, about `N/(2M+1)`:
   a median of eight at 25 times the inefficiency, half of such series
   between six and twelve. With eight the truth lies within one error 65% of
   the time and within two 92%, not 68% and 95%.
5. **Stopping at the first look whose error is within the target** keeps the
   looks where the error reads low.

## The remedy, chosen on the registered set

Chosen after the counts above by looking at the registered set only, as this
registration requires, and committed with its count here before the held-out
set was run. Five changes, in `statistics.py` and `simulation/stopping.py`:

1. **The inefficiency is corrected for the sample mean**, by the factor in
   cause 3 above.
2. **After a discard, the error is the whole run's**, scaled to the frames
   kept, unless discarding gained at least twice the independent samples
   (cause 1). A real relaxation gains far more than twice; on stationary
   series 25 to 100 times their inefficiency, noise alone gained twice in
   under 4% of them.
3. **The start discarded is the latest that keeps within a tenth of the most
   independent samples** any start keeps, not the start that keeps the most,
   which leaves the most of a relaxation in the mean. It costs at most a
   tenth of the samples.
4. **A correlated series resolves its correlation time at 25 independent
   samples** by its own count (cause 2), replacing the halving check.
5. **The rule widens each run's error by Student's t** at the error's own
   degrees of freedom, `N/(2M+1)`, recorded with every mean (cause 4), **and
   judges a single run alone only once its mean rests on 50 independent
   samples** (cause 5). Replicas need no such floor; their spread checks what
   each claims.

Tried on the registered set and not taken: confirming a met target at the
next look (it raised a single run's coverage less than judging it on 50
independent samples did, and sent more replica studies to the ceiling); a test
of the first half of what was kept against the second, pooled over replicas
(it barely moved the transient: a bias the size of the error is the size of
the test's own noise); requiring 50 independent samples of every analysis
(replicas then ran 39 ns where 26 sufficed); and a start within a fifth
rather than a tenth (the transient's best, 66.9% and 91.4%, but slow single
runs reached the ceiling in 13% of studies).

### Counted on the registered set

Every study is in
[`stopping-calibration-remedy-registered.json`](stopping-calibration-remedy-registered.json).

| Case | Determined | At the ceiling | Median production | Within 1 error | Within 2 | Floors | Holds | Fixed length, within 1 / 2 |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 0 | 25.0 ns | 65.2% | 92.9% | 62.4%, 92.8% | yes | 69.5% / 94.9% (928 given at 25.0 ns) |
| `fast_three_replicas` | 990 of 1000 (99.0%) | 10 | 26.1 ns | 69.8% | 96.7% | 62.4%, 92.8% | yes | 73.8% / 96.7% (839 given at 26.1 ns) |
| `slow_one_run` | 461 of 500 (92.2%) | 39 | 258.4 ns | 66.2% | 90.7% | 59.6%, 91.6% | no | 68.9% / 94.9% (473 given at 258.4 ns) |
| `slow_three_replicas` | 294 of 500 (58.8%) | 206 | 200.0 ns | 66.7% | 94.2% | 57.4%, 90.6% | yes | 72.7% / 97.0% (333 given at 200.0 ns) |
| `transient_three_replicas` | 987 of 1000 (98.7%) | 13 | 31.9 ns | 61.2% | 88.5% | 62.3%, 92.8% | no | 66.4% / 93.9% (724 given at 31.9 ns) |
| `two_states_one_start` | 54 of 500 (10.8%) | 446 | 24.3 ns | 0.0% | 0.0% | 42.9%, 84.1% | no | 59.8% / 68.5% (127 given at 24.3 ns) |
| `two_states_drawn_starts` | 43 of 500 (8.6%) | 457 | 24.3 ns | 0.0% | 0.0% | 39.9%, 82.7% | no | 62.3% / 72.1% (122 given at 24.3 ns) |

| Series | Length (x inefficiency) | Said unresolved | Withheld | Given within 1 / 2 errors |
|---|---|---|---|---|
| fast | 1.25 | 415 of 500 | 455 | 4.4% / 13.3% (45 given) |
| fast | 5 | 499 of 500 | 499 | 0.0% / 0.0% (1 given) |
| fast | 12.5 | 468 of 500 | 468 | 37.5% / 65.6% (32 given) |
| fast | 50 | 72 of 500 | 72 | 61.7% / 91.1% (428 given) |
| fast | 100 | 6 of 500 | 6 | 66.0% / 94.3% (494 given) |
| fast | 250 | 0 of 500 | 0 | 69.4% / 96.4% (500 given) |
| slow | 1.25 | 499 of 500 | 499 | 0.0% / 0.0% (1 given) |
| slow | 5 | 498 of 500 | 498 | 0.0% / 50.0% (2 given) |
| slow | 12.5 | 475 of 500 | 475 | 36.0% / 60.0% (25 given) |
| slow | 50 | 79 of 500 | 79 | 63.9% / 90.5% (421 given) |
| slow | 100 | 3 of 500 | 3 | 70.6% / 95.4% (497 given) |
| slow | 250 | 0 of 500 | 0 | 71.6% / 96.8% (500 given) |

- **The stated precision holds** for `fast_one_run`, `fast_three_replicas` and
  `slow_three_replicas`. It does not for `slow_one_run` within two errors
  (90.7% against 91.6%), nor for `transient_three_replicas` (61.2% and 88.5%,
  against 62.3% and 92.8%), whose mean `(value - truth) / error` fell from
  +1.05 to +0.43 and is not gone.
- **The rule is usable** on `fast_three_replicas` (99.0%), `slow_one_run`
  (92.2%) and `transient_three_replicas` (98.7%), and not on
  `slow_three_replicas` (58.8%): each replica now needs about 25 times its
  4 ns inefficiency, 100 ns, before its mean is given, and the ceiling is
  200 ns.
- **The cost is length.** A single fast run stopped at a median of 25 ns
  rather than 6.6 ns, since one run is judged alone only on 50 independent
  samples; the replicas at 26 ns rather than 32, since none is withheld at
  random.
- **Two states.** Studies trapped in one state looked determined more often:
  54 of 500 started together (10.8%, from 7.4%) and 43 of 500 with drawn
  starts (8.6%, from 4.6%), every one with the truth outside two errors. The
  random withholding had blocked some of these stops by accident; what tests
  trapping is independent starts, and three replicas from one structure, or
  from two states drawn at random, are too few.
- **The check.** At 100 and 250 times its inefficiency a stationary series is
  withheld in at most 1.2% of cases, from 19% to 30%; at 50 times, in 14% to
  16%, from 39% to 41%. At 1.25 and 5 times, 49 of 2000 means are given, from
  371.

### What the held-out set is to show

Written before it was counted. The held-out set is study indices 1000 to
1999 (500 to 999 for the cases of 500 studies) and 500 to 999 for the check,
run with the code committed with this section. The remedy is adopted if each
claim that holds for it above holds there too: the stated precision for
`fast_one_run`, `fast_three_replicas` and `slow_three_replicas`, and
usability for `fast_three_replicas`, `slow_one_run` and
`transient_three_replicas`. The claims that fail above are not expected to
hold there and do not decide it. Both results are reported, whichever way
they go.

## Result on the held-out set

**Counted 2026-10-01**, after the section above was committed, with the same
code: study indices 1000 to 1999 (500 to 999 for the cases of 500 studies) and
500 to 999 for the check. Every study is in
[`stopping-calibration-heldout.json`](stopping-calibration-heldout.json).
**Every claim the remedy was to show holds, so it is adopted.**

What fails, first:

- **The transient's precision does not hold**, as above: 60.3% within one
  error and 87.3% within two, a mean `(value - truth) / error` of +0.47.
- **Slow replicas reach the ceiling** in 218 of 500 studies (56.4% end
  determined).
- **Two states.** 67 of 500 studies started together (13.4%) and 45 of 500
  with drawn starts (9.0%) looked determined while trapped, every one with the
  truth outside two errors.
- **The check** still withholds 13% to 14% of stationary series 50 times their
  inefficiency, and gives 53 of 2000 means at 1.25 and 5 times.

| Case | Determined | At the ceiling | Median production | Within 1 error | Within 2 | Floors | Holds | Fixed length, within 1 / 2 |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 0 | 25.2 ns | 65.4% | 93.5% | 62.4%, 92.8% | yes | 67.2% / 94.7% (935 given at 25.2 ns) |
| `fast_three_replicas` | 990 of 1000 (99.0%) | 10 | 26.6 ns | 68.3% | 96.4% | 62.4%, 92.8% | yes | 70.7% / 94.9% (840 given at 26.6 ns) |
| `slow_one_run` | 467 of 500 (93.4%) | 33 | 242.8 ns | 65.5% | 94.4% | 59.7%, 91.6% | yes | 67.9% / 95.8% (449 given at 242.8 ns) |
| `slow_three_replicas` | 282 of 500 (56.4%) | 218 | 200.0 ns | 69.2% | 94.7% | 57.2%, 90.5% | yes | 69.0% / 96.0% (326 given at 200.0 ns) |
| `transient_three_replicas` | 985 of 1000 (98.5%) | 15 | 31.2 ns | 60.3% | 87.3% | 62.3%, 92.8% | no | 65.6% / 94.4% (695 given at 31.2 ns) |
| `two_states_one_start` | 67 of 500 (13.4%) | 433 | 19.5 ns | 0.0% | 0.0% | 45.5%, 85.3% | no | 61.5% / 72.6% (135 given at 19.5 ns) |
| `two_states_drawn_starts` | 45 of 500 (9.0%) | 455 | 22.8 ns | 0.0% | 0.0% | 40.5%, 83.0% | no | 71.3% / 80.9% (136 given at 22.8 ns) |

| Series | Length (x inefficiency) | Said unresolved | Withheld | Given within 1 / 2 errors |
|---|---|---|---|---|
| fast | 1.25 | 421 of 500 | 453 | 6.4% / 10.6% (47 given) |
| fast | 5 | 495 of 500 | 495 | 20.0% / 20.0% (5 given) |
| fast | 12.5 | 474 of 500 | 474 | 26.9% / 50.0% (26 given) |
| fast | 50 | 66 of 500 | 66 | 64.3% / 93.3% (434 given) |
| fast | 100 | 6 of 500 | 6 | 68.4% / 95.3% (494 given) |
| fast | 250 | 0 of 500 | 0 | 66.8% / 94.4% (500 given) |
| slow | 1.25 | 499 of 500 | 499 | 0.0% / 0.0% (1 given) |
| slow | 5 | 500 of 500 | 500 | n/a / n/a (0 given) |
| slow | 12.5 | 473 of 500 | 473 | 40.7% / 63.0% (27 given) |
| slow | 50 | 69 of 500 | 69 | 64.0% / 93.5% (431 given) |
| slow | 100 | 10 of 500 | 10 | 66.9% / 94.7% (490 given) |
| slow | 250 | 0 of 500 | 0 | 67.4% / 95.4% (500 given) |

What holds:

- **The stated precision** for `fast_one_run` (65.4% and 93.5%),
  `fast_three_replicas` (68.3% and 96.4%) and `slow_three_replicas` (69.2% and
  94.7%), and also for `slow_one_run` (65.5% and 94.4%), which narrowly missed
  within two errors on the registered set.
- **Usability** for `fast_three_replicas` (99.0%), `slow_one_run` (93.4%) and
  `transient_three_replicas` (98.5%).
- The root mean square of `(value - truth) / error` was 1.00 to 1.09 for the
  four stationary cases, from 1.13 to 5.49 as registered.

## A second remedy: the start replicas share

What the held-out set left failing above, a relaxation shared by replicas
from one start, was examined on the registered set after it was counted. Each
run's own equilibration detection sees the relaxation through that run's
noise and keeps a little of it, and three replicas keep the same little.
Chosen on the registered set: **before replicas are judged, the start is
found again on their frame-by-frame average** (`statistics.shared_start`),
where the relaxation is the same and the noise smaller by the square root of
the replicas, and **each run's mean is taken from the later of its own start
and that one** (`simulation.stopping.share_the_start`, from the series each
analysis writes beside its record; the harness now writes it too). A single
run is unchanged.

### Counted on the registered set

Single runs are as above and were not counted again. Every replica study is
in
[`stopping-calibration-shared-start-registered.json`](stopping-calibration-shared-start-registered.json).

| Case | Determined | At the ceiling | Median production | Within 1 error | Within 2 | Floors | Holds | Fixed length, within 1 / 2 |
|---|---|---|---|---|---|---|---|---|
| `fast_three_replicas` | 990 of 1000 (99.0%) | 10 | 27.4 ns | 70.7% | 96.1% | 62.4%, 92.8% | yes | 73.5% / 97.4% (821 given at 27.4 ns) |
| `slow_three_replicas` | 272 of 500 (54.4%) | 228 | 200.0 ns | 68.0% | 93.8% | 57.0%, 90.4% | yes | 71.6% / 97.6% (292 given at 200.0 ns) |
| `transient_three_replicas` | 988 of 1000 (98.8%) | 12 | 44.2 ns | 65.1% | 93.0% | 62.4%, 92.8% | yes | 72.5% / 97.3% (746 given at 44.2 ns) |
| `two_states_one_start` | 36 of 500 (7.2%) | 464 | 20.6 ns | 0.0% | 0.0% | 37.2%, 81.6% | no | 57.8% / 62.5% (64 given at 20.6 ns) |
| `two_states_drawn_starts` | 21 of 500 (4.2%) | 479 | 25.4 ns | 0.0% | 0.0% | 27.6%, 77.3% | no | 65.7% / 75.7% (70 given at 25.4 ns) |

- **The transient now holds**: 65.1% within one error and 93.0% within two,
  from 61.2% and 88.5%, and the mean `(value - truth) / error` fell from
  +0.43 to +0.13. It costs length: a median of 44 ns per replica, from 32.
- **Two states.** Studies trapped in one state looked determined less often:
  36 of 500 started together (7.2%, from 10.8%) and 21 of 500 with drawn
  starts (4.2%, from 8.6%).
- Fast and slow replicas still hold. Slow replicas reach the ceiling a
  little more often (228 of 500, from 206).

### What the second held-out set is to show

Written before it was counted. Neither set above was used to choose this, but
the first held-out set has been read, so the shared start is counted on a
second: study indices 2000 to 2999 for the cases of 1000 studies and 1000 to
1499 for those of 500, the replica cases only, with the code committed with
this section. It is adopted if the stated precision holds there for
`fast_three_replicas`, `slow_three_replicas` and `transient_three_replicas`,
and the rule is usable there on `fast_three_replicas` and
`transient_three_replicas`. Both results are reported, whichever way they go.

### Result on the second held-out set

**Counted 2026-10-01**, after the section above was committed, with the same
code. Every study is in
[`stopping-calibration-shared-start-heldout.json`](stopping-calibration-shared-start-heldout.json).
**Every claim it was to show holds, so the shared start is adopted.**

What fails, first: slow replicas reach the 200 ns ceiling in 259 of 500
studies (48.2% end determined), and studies trapped in one of two states
looked determined in 31 of 500 started together (6.2%) and 17 of 500 with
drawn starts (3.4%), every one with the truth outside two errors.

| Case | Determined | At the ceiling | Median production | Within 1 error | Within 2 | Floors | Holds | Fixed length, within 1 / 2 |
|---|---|---|---|---|---|---|---|---|
| `fast_three_replicas` | 979 of 1000 (97.9%) | 21 | 27.5 ns | 67.4% | 94.3% | 62.3%, 92.8% | yes | 69.7% / 96.1% (829 given at 27.5 ns) |
| `slow_three_replicas` | 241 of 500 (48.2%) | 259 | 200.0 ns | 68.0% | 94.2% | 56.3%, 90.1% | yes | 69.3% / 94.8% (287 given at 200.0 ns) |
| `transient_three_replicas` | 986 of 1000 (98.6%) | 14 | 44.6 ns | 68.6% | 94.3% | 62.3%, 92.8% | yes | 71.4% / 95.6% (773 given at 44.6 ns) |
| `two_states_one_start` | 31 of 500 (6.2%) | 469 | 20.0 ns | 0.0% | 0.0% | 34.8%, 80.5% | no | 47.5% / 50.8% (59 given at 20.0 ns) |
| `two_states_drawn_starts` | 17 of 500 (3.4%) | 483 | 26.2 ns | 0.0% | 0.0% | 23.1%, 75.2% | no | 72.5% / 75.4% (69 given at 26.2 ns) |

What holds: the stated precision for `fast_three_replicas` (67.4% and
94.3%), `slow_three_replicas` (68.0% and 94.2%) and
`transient_three_replicas` (68.6% and 94.3%, a mean `(value - truth) /
error` of +0.18), and usability for `fast_three_replicas` (97.9%) and
`transient_three_replicas` (98.6%).

## A third remedy: the trend judged against its own error

**Written 2026-10-18.** A mean was withheld as still drifting
(`analysis.sampling.still_drifting`) only where its averaged frames' first
and last thirds differed by two of the frames' spreads. That bar does not
tighten as a run grows, while the mean's error does. On AR(1) frames 500
inefficiencies long under a decay of one spread over half the run, every
mean was determined, a median five of its errors from the value the decay
was heading to.

**The remedy** (`statistics.trend_in_errors`, `DRIFT_IN_ERRORS`): the
least-squares slope of the averaged frames over frame number, divided by its
error with the residuals taken as correlated over the series' own
inefficiency, as the mean's error takes it. A trend of 2.5 times its error
withholds the mean, beside the spread's test. `MEAN_RULES` becomes 3.

**Chosen outside both sets**, on series drawn from `default_rng` with seeds
424242, 777, 99 and 31337, before either set was run with it. At 2.5 a
stationary series 25 to 500 inefficiencies long is withheld for its trend
in 0.2% to 0.8% of cases, and the decay above in about two of five at 500
inefficiencies, about one in thirty at 100. *(Corrected 2026-10-20, after
review: for long series the rate tends to P(|z| >= 2.5) = 1.2%, and a
reviewer measured 1.4% to 1.7% on AR(1) series 250 to 1000 inefficiencies
long; the 0.2% to 0.8% holds for the lengths first tried, whose trend error
reads wide.)* A threshold of 2.0 was tried
first and not taken: it withheld 3% to 7% of stationary series, and a study
of ten analyses or a run joined from ten segments would then have one
withheld falsely in about one case in five.

**Two cases registered with it**, appended after the seven so that theirs
keep their numbers and seeds (case numbers 7 and 8): the fast series
starting 3 sigma (0.15) away and relaxing over 3000 frames (30 ns), ten
times slower than the transient's and slower than the first piece, as one
run (`slow_transient_one_run`, 1000 studies, 2 ns first piece, 100 ns
ceiling) and as three replicas (`slow_transient_three_replicas`, the same).
They have no threshold; what is reported is how often a study is determined
with the truth outside two of its errors.

**Disclosed:** the remedy was chosen knowing that, by the reasoning in its
docstring, a relaxation slower than the run cannot be seen from within it;
the two cases were added to measure that, not to show the remedy works.

### Counted on the registered set

Study indices 0 to 999 (0 to 499 for the cases of 500 studies) and 0 to 499
for the check, with the remedy, and with `main` as it was on 2026-10-18
(`edc75f8e`, before it) on the same seeds, because the counts of 2026-10-01
above predate other changes and are not the same code. *(Noted 2026-10-20:
this section and the remedy were committed on 2026-10-18 as `5ed474d` on
`edc75f8e`, in the Physics session's copy, and the held-out set was counted
with that commit. It reaches GitHub carried onto later commits by rebase,
which changed its hash and nothing on the path counted: the commits
between touch none of `simulation/stopping.py`,
`validation/stopping_calibration.py` or `refusals.py`, and in
`statistics.py` only the reading of joined runs (`summarise_segments` and
its drift test), which neither the stopping rule nor the check calls.)* Every study is in
[`stopping-calibration-trend-registered.json`](stopping-calibration-trend-registered.json)
(the remedy) and
[`stopping-calibration-trend-baseline.json`](stopping-calibration-trend-baseline.json)
(today's `main`).

What fails, first:

- **The slow transient is not seen, with or without the remedy.** One run:
  997 of 1000 determined at a median 39.4 ns, the truth within one error in
  0.3% and within two in 1.5% (today's `main`: 1000, 0.3%, 1.1%). Three
  replicas: 945 of 1000 at 58.6 ns, 0.3% and 1.6% (today's `main`: 967,
  0.3%, 1.3%). The window a mean is taken over, after equilibration is
  detected, sees about half of the mean's bias as a trend, and the error of
  a trend over a window is about 3.5 times the error of the window's mean,
  so a trend a mean five errors off shows at about one of its own errors.
  Replicas from one structure share the relaxation. Only starts from
  different structures can show it; the report now says so.
- **The transient's precision does not hold**: 92.7% within two errors
  against a floor of 92.8%. It does not hold on today's `main` either
  (92.5%, from 93.0% counted on 2026-10-01 with the shared start): something
  changed since then, and that is reported to the coordinating session to
  find. The remedy changes 23 of its 1000 studies.
- **Two states**, unchanged by the remedy: 31 of 500 studies started together
  and 31 of 500 with drawn starts looked determined while trapped, every one
  with the truth outside two errors.

| Case | Determined | At the ceiling | Median production | Within 1 error | Within 2 | Floors | Holds | Fixed length, within 1 / 2 |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 0 | 25.4 ns | 65.0% | 93.0% | 62.4%, 92.8% | yes | 69.0% / 94.8% (930 given at 25.4 ns) |
| `fast_three_replicas` | 988 of 1000 (98.8%) | 12 | 28.6 ns | 72.0% | 95.4% | 62.4%, 92.8% | yes | 74.7% / 97.5% (856 given at 28.6 ns) |
| `slow_one_run` | 459 of 500 (91.8%) | 41 | 255.1 ns | 68.0% | 92.6% | 59.6%, 91.6% | yes | 69.3% / 94.7% (472 given at 255.1 ns) |
| `slow_three_replicas` | 273 of 500 (54.6%) | 227 | 200.0 ns | 67.8% | 93.0% | 57.0%, 90.4% | yes | 71.7% / 97.6% (290 given at 200.0 ns) |
| `transient_three_replicas` | 980 of 1000 (98.0%) | 20 | 48.5 ns | 66.9% | 92.7% | 62.3%, 92.8% | no | 72.5% / 96.3% (814 given at 48.5 ns) |
| `two_states_one_start` | 31 of 500 (6.2%) | 469 | 20.0 ns | 0.0% | 0.0% | 34.8%, 80.5% | no | 50.0% / 54.7% (64 given at 20.0 ns) |
| `two_states_drawn_starts` | 31 of 500 (6.2%) | 469 | 21.6 ns | 0.0% | 0.0% | 34.8%, 80.5% | no | 66.1% / 67.7% (62 given at 21.6 ns) |
| `slow_transient_one_run` | 997 of 1000 (99.7%) | 3 | 39.4 ns | 0.3% | 1.5% | 62.4%, 92.8% | no | 0.0% / 0.0% (856 given at 39.4 ns) |
| `slow_transient_three_replicas` | 945 of 1000 (94.5%) | 55 | 58.6 ns | 0.3% | 1.6% | 62.2%, 92.7% | no | 0.0% / 0.0% (827 given at 58.6 ns) |

Against today's `main` on the same seeds, study by study, the remedy changed
how (outcome or production) 3 of 1000 `fast_one_run` studies ended, 13 of
`fast_three_replicas`, 1 of 500 `slow_one_run`, 4 of `slow_three_replicas`,
23 of `transient_three_replicas`, none of either two-state case (one
`two_states_drawn_starts` study took 5 rounds rather than 7 to the same
end), 100 of
`slow_transient_one_run` and 74 of `slow_transient_three_replicas` (among
those that ended determined either way, the truth within two errors in 0%
before and 4% after, and 2% and 8%).

What holds: the stated precision for `fast_one_run`, `fast_three_replicas`,
`slow_one_run` and `slow_three_replicas`, and usability for
`fast_three_replicas` (98.8%), `slow_one_run` (91.8%) and
`transient_three_replicas` (98.0%).

**What it does not do** (found in review, 2026-10-20, on synthetic series
outside both sets): it lowers how often a wrong mean is given, and the means
still given are hardly better centred (a decay of one spread over half a run
500 inefficiencies long: 38.5% withheld, the median distance of the rest
from the asymptote 5.1 errors before and 4.6 after). A slow oscillation, or
a slow stationary mode carrying a few percent of the variance, also trends
across one window, and is withheld under the same code in 7% to 37% of
runs; withholding is right there (the errors given were not), the label
"still drifting" less so. For a slow oscillation the means still given are
worse centred than before (half a period over a run 500 inefficiencies
long: 40.7% withheld, the truth within two errors of the rest in 4.0%, from
13.8% of all before), because the runs withheld are those whose window
crossed the middle of the swing. A run read as joined segments
(`summarise_segments`) has each segment judged on its own, and is withheld
when one is: stationary runs of 3 to 10 segments were withheld for a
segment's trend in 1.3% to 7% of cases in review, against none before.

**The check.** A stationary series is withheld for any reason, with the
remedy against today's `main`: the fast series at 50, 100 and 250 times its
inefficiency in 73, 7 and 3 of 500 (72, 6 and 0), the slow in 80, 4 and 2 of
500 (79, 3 and 0). At 1.25 to 12.5 times it is unchanged.

### What the third held-out set is to show

Written before it was counted. The third held-out set is study indices 3000
to 3999 (1500 to 1999 for the cases of 500 studies) for the seven cases,
1000 to 1999 for the two slow transients, and 1000 to 1499 for the check, run
with the code committed with this section. The remedy is adopted if each
claim that holds for it above holds there too: the stated precision for
`fast_one_run`, `fast_three_replicas`, `slow_one_run` and
`slow_three_replicas`, and usability for `fast_three_replicas`,
`slow_one_run` and `transient_three_replicas`. The transient's precision,
which fails above with and without the remedy, does not decide it. Both
results are reported, whichever way they go.

### Result on the third held-out set

**Counted 2026-10-20**, after the section above was committed, with that
code (`5ed474d`, see the note above; the commit after it reads a withheld
mean in the report and computes the trend in one pass, with the same numbers
to rounding): study
indices 3000 to 3999 (1500 to 1999 for the cases of 500 studies), 1000 to
1999 for the two slow transients and 1000 to 1499 for the check. Every study
is in
[`stopping-calibration-trend-heldout.json`](stopping-calibration-trend-heldout.json).
**Every claim the remedy was to show holds, so it is adopted.**

What fails, first:

- **The slow transient is not seen**, as on the registered set: one run,
  995 of 1000 determined at a median 39.5 ns with the truth within two
  errors in 1.2%; three replicas, 959 at 56.6 ns, 2.9%.
- **Two states.** 40 of 500 studies started together (8.0%) and 27 of 500
  with drawn starts (5.4%) looked determined while trapped, every one with
  the truth outside two errors.
- **Slow replicas reach the ceiling** in 232 of 500 studies (53.6% end
  determined).

| Case | Determined | At the ceiling | Median production | Within 1 error | Within 2 | Floors | Holds | Fixed length, within 1 / 2 |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 0 | 25.3 ns | 66.9% | 93.5% | 62.4%, 92.8% | yes | 68.2% / 93.0% (932 given at 25.3 ns) |
| `fast_three_replicas` | 982 of 1000 (98.2%) | 18 | 28.2 ns | 68.1% | 94.0% | 62.3%, 92.8% | yes | 70.7% / 96.2% (832 given at 28.2 ns) |
| `slow_one_run` | 471 of 500 (94.2%) | 29 | 249.6 ns | 64.1% | 94.3% | 59.7%, 91.6% | yes | 65.1% / 92.4% (476 given at 249.6 ns) |
| `slow_three_replicas` | 268 of 500 (53.6%) | 232 | 200.0 ns | 67.2% | 96.6% | 56.9%, 90.4% | yes | 67.4% / 95.8% (261 given at 200.0 ns) |
| `transient_three_replicas` | 984 of 1000 (98.4%) | 16 | 49.3 ns | 69.3% | 94.7% | 62.3%, 92.8% | yes | 72.7% / 96.5% (805 given at 49.3 ns) |
| `two_states_one_start` | 40 of 500 (8.0%) | 460 | 20.0 ns | 0.0% | 0.0% | 38.8%, 82.3% | no | 55.8% / 61.5% (52 given at 20.0 ns) |
| `two_states_drawn_starts` | 27 of 500 (5.4%) | 473 | 26.2 ns | 0.0% | 0.0% | 32.4%, 79.4% | no | 72.4% / 75.0% (76 given at 26.2 ns) |
| `slow_transient_one_run` | 995 of 1000 (99.5%) | 5 | 39.5 ns | 0.2% | 1.2% | 62.4%, 92.8% | no | 0.0% / 0.0% (860 given at 39.5 ns) |
| `slow_transient_three_replicas` | 959 of 1000 (95.9%) | 41 | 56.6 ns | 0.4% | 2.9% | 62.3%, 92.8% | no | 0.0% / 0.0% (816 given at 56.6 ns) |

What holds: the stated precision for `fast_one_run` (66.9% and 93.5%),
`fast_three_replicas` (68.1% and 94.0%), `slow_one_run` (64.1% and 94.3%)
and `slow_three_replicas` (67.2% and 96.6%), and usability for
`fast_three_replicas` (98.2%), `slow_one_run` (94.2%) and
`transient_three_replicas` (98.4%). The transient's precision, which did not
decide it, holds here (69.3% and 94.7%).

**The check.** A stationary series is withheld for any reason: the fast at
50, 100 and 250 times its inefficiency in 77, 9 and 2 of 500 (77, 8 and 0
said unresolved), the slow in 71, 8 and 3 (70, 5 and 0).

## A fourth remedy: slow motions, and formations of a contact

**Registered 2026-12-23, before either is in the package and before the full
counts below.** What had been measured by then is in the next paragraph, under
"Disclosed" and in the last lines.

The inefficiency is summed until the first pair of lags that is not positive,
so a slow motion holding a small share of the variance is lost in the noise of
the correlation, and the error given is too small. Measured on 1500 synthetic
runs of 2000 frames, with four fifths of the variance in noise of inefficiency
10 frames and one fifth in a mode whose correlation time is a fifth of the
run: 82% are given an error, and in 40% of all runs the truth lies outside its
95% interval (Student's t). The size depends on the fast noise: with an
inefficiency of 39 frames, 59% and 21% (1500 runs).

### The rule

For a series of `n` frames, 60 or more, whose mean would be given with
standard error `SE` after leaving out `discard` frames:

- Take the series from frame `min(discard, floor(0.2 n))` on: the first fifth
  left out at most. Call its length `m` and its values less their mean `c_t`,
  `t = 0 ... m - 1`.
- Take its four slowest cosine waves, `L_j = (2/m) (sum_t c_t cos(pi j (t +
  1/2) / m))^2` for `j = 1, 2, 3, 4`.
- The mean is withheld where the mean of the four is over `3.32 SE^2 (n -
  discard)`. `SE^2 (n - discard)` is the long-run variance the error implies,
  and 3.32 the 1% point of chi-square on 4 degrees of freedom, over 4.

It only withholds: no mean and no error that is still given changes. It comes
after every check there is now. It is judged on each run's own series; in
replicas, whose means are taken again from the start they share, `discard` and
`SE` are those of that mean. `SE` is the standard error recorded, before
Student's t widens it. The mean is withheld under the code
`analysis.sampling.correlation_unresolved`, so the stopping rule asks for more
production as it does for any mean withheld under that code. `MEAN_RULES`
becomes 6.

**Occupancies.** An interaction's occupancy is given an error only where the
contact was seen to form 10 times or more (its `episodes`: unbroken stretches
present, one already there in the first frame included). Two are enough now.

### What is counted

- **The nine cases and the check**, with the rule and without it on the same
  seeds and otherwise the same code: study indices 0 to 999 (0 to 499 for the
  cases of 500 studies, and for the check). This is the registered set.
- **One new case**, `fast_and_slow_one_run`, appended as case number 9: a mean
  of 1.0 and a spread of 0.05, the sum of AR(1) noise of phi 0.95 and spread
  `0.05 sqrt(0.8)` and AR(1) noise of phi `exp(-1/400)` (a correlation time of
  4 ns) and spread `0.05 sqrt(0.2)`, both started stationary. One run, a
  target of 0.01, a first piece of 5 ns, a ceiling of 200 ns, 500 studies. The
  study's one generator draws the fast start, then the slow, and in each piece
  the fast noise, then the slow.
- **Occupancies**: a contact over 2000 frames, present a share `p` of 0.2, 0.5
  or 0.9 of the time, with `F` = 5, 10, 20 or 50 formations expected. The
  first state is present with probability `p`; stays are geometric, with means
  `2000 p / F` frames present and `2000 (1 - p) / F` absent. The generator of
  run `i`, `SeedSequence([200, i, F, 100 p])`, draws the first state, then the
  stays in order. `i` from 0 to 1999 is the registered set. Counted, from 2
  formations and from 10: the share of runs given an error, and the share of
  those with `p` within 1.96 of it.
- **The held-out set**: study indices 4000 to 4999 (2000 to 2499 for the cases
  of 500 of the first seven), 2000 to 2999 for the two slow transients, 500 to
  999 for the new case, 1500 to 1999 for the withholding check, and `i` from
  2000 to 3999 for the occupancies. None of these has been read. It is counted
  for the rule on slow motions if claims 1 to 6 hold on the registered set,
  and for the occupancies if claim 7 does, each apart from the other.

### What counts as passing

Each on the registered set, then each again on the held-out set:

1. The stated precision holds for `fast_one_run`, `fast_three_replicas`,
   `slow_one_run` and `slow_three_replicas`, by the floors above.
2. The stopping rule is usable on `fast_three_replicas`, `slow_one_run` and
   `transient_three_replicas`: 90% or more end determined.
3. It does what it is for: `slow_transient_one_run` studies determined with
   the truth outside two errors are at most half as many as without it.
4. It costs little. At 50, 100 and 250 times the inefficiency, the withholding
   check counts at most 10 more of 500 stationary series withheld than without
   it, in each of the six rows. `slow_three_replicas` ends determined in at
   most 25 fewer of its 500 studies.
5. It does no harm where it is meant to help: in `fast_and_slow_one_run`, let
   `q` be the share of determined studies with the truth within two errors
   without the rule, and `k` the number determined with it. The same share
   with the rule is at least `q - 2 sqrt(q (1 - q) / k)`. With `k` = 0 the
   claim fails.
6. The verdicts of the 51 corpus cases (`validation/corpus.py`) are all
   unchanged. The corpus has no held-out set and is read once, with the code
   as committed.
7. Occupancies, from 10 formations: in each of the six kinds with 20 or 50
   expected, an error is given in at least 90% of the 2000 runs, and at least
   90% of those hold the truth.

The precision of `transient_three_replicas` is reported and decides nothing,
as for the third remedy: it missed its floor on the registered set then, and
may again. The two-state cases and the three-replica slow transient are
reported and have no threshold.

### What would make us not adopt it

- Any of claims 1 to 6 failing on either set: the rule on slow motions is not
  adopted. Claim 7 failing: the 10 formations are not. The two are judged
  apart.
- **The ten finished runs of V5r** (trypsin with charged benzamidine, 20 ns
  each; RMSD and Rg together), read before the counts by a script that only
  reads and uses version 2.6.1's own `statistics.summarise`, each run's mean
  from its own start. For each error now given, take the run's mean less the mean of the other nine (those
  with no error included) over `SE sqrt(10/9)`, and the average of its square:
  about 1 where errors are honest. The work on slow motions stops, and that is
  reported, where
  - three or more errors would be withheld and their average square is under
    2: errors that were fair; or
  - fewer than three would be withheld and the average square of those kept is
    4 or more: the rule misses what is wrong there.

  Anything else lets the counts go on and **is no evidence for the rule**.
  V5r's errors were already known to be too small, so most rules that withhold
  would pass: one that withholds 3 to 5 of them at random is stopped in 0.4%
  to 15% of simulated trials, for errors 5.5 to 2.8 times too small.
- The threshold, the number of waves, the fifth and the 10 are not changed
  after any of these is read. Another rule would be another registration.

Both results are reported, whichever way they go, what fails first.

### Disclosed before registration

- **The rule was tried first** on synthetic series outside both sets: fast
  noise with a slow mode, two states, and relaxations, about 40 kinds at 2000
  frames and 10 at 20,000.
- **Two earlier versions were then counted on part of the registered set, and
  this one was chosen knowing those counts.** Both had two checks more: the
  slowest wave alone, and the largest lag summed, as `4 x lag / m`. With
  limits of 4.48 (slowest wave), 2.33 (mean of four) and 0.13 (lag), 96, 24
  and 24 of 500 fast series and 107, 14 and 16 slow were withheld at 50, 100
  and 250 times the inefficiency; `slow_one_run` ended determined in 176 of
  200 and `slow_transient_one_run` in 52 of 300. With 6.63, 3.32 and 0.15: 77,
  14 and 5, and 92, 6 and 3; 178 of 200 and 80 of 300. The two checks were
  dropped because they withheld more honest runs for little gain. No held-out
  set was read for any version.
- **Part of the registered set has been read** with this rule patched in, and
  without it, on the same seeds:

| Case | Studies read | Determined, without | With | Within 1 / 2 errors, without | With |
|---|---|---|---|---|---|
| `fast_one_run` | 500 | 500 | 500 | 65.6% / 93.2% | 65.6% / 93.2% |
| `slow_one_run` | 200 | 181 | 179 | 65.2% / 92.3% | 65.9% / 92.2% |
| `fast_three_replicas` | 200 | 198 | 198 | not kept | 75.3% / 93.9% |
| `transient_three_replicas` | 200 | 197 | 197 | not kept | 62.9% / 92.4% |
| `slow_transient_one_run` | 300 | 299 | 115 | 0.0% / 1.7% | 0.0% / 0.0% |
| `two_states_one_start` | 150 | 12 | 9 | 0.0% / 0.0% | 0.0% / 0.0% |

  `slow_one_run`'s 179 of 200 is 89.5%, under the 90% that claim 2 asks of all
  500. Without the rule it was 459 of 500 on this set when the third remedy
  was counted (above), nine to spare. The claim is kept as it was and may
  fail. `transient_three_replicas`' 92.4% is under the 92.8% floor of 1000
  studies.
- `slow_three_replicas` and the new case have not been read with this rule.
  Without it, `slow_three_replicas` ended determined in 273 of 500 (above).
- **The withholding check has been read whole** on the registered set, 500
  series a row, so that part of claim 4 is known to hold there and is tested
  only on the held-out set: withheld at 50, 100 and 250 times the
  inefficiency, the fast series in 73, 7 and 3 without the rule and 75, 8 and
  4 with it, the slow in 80, 4 and 2 and 84, 4 and 2.
- **The corpus has been read** with the rule: all 51 cases agree. Claim 6
  guards the code that will be written.
- **Occupancies were tried** on 2000 runs of each kind with other seeds. At 20
  formations expected, 92%, 99% and 100% (present 50%, 20% and 90% of the
  time) were given an error from 10 seen, and 93%, 92% and 91% of those held
  the truth. That 91% is about 1.5 standard errors above what claim 7 asks, so
  it may fail by chance. At 10 expected the 10 also takes errors that were
  fair: for a contact present 90% of the time, 98% are given now, 66% then.
  Where a contact flickers, each flicker counts as a formation and the 10
  changes little.
- **V5r's published numbers were known**: from its own start, an RMSD error
  given by 5 of 10 runs and an Rg error by 8 (4 and 5 from the start the ten
  share); the spread of the means that have an error, 5.5 and 2.8 times those
  errors. Also known, with every run's mean taken from the start
  the ten share: a spread of 0.0060 nm (RMSD) and 0.0022 nm (Rg) over all ten
  runs, and 0.0061 and 0.0009 nm over those with an error; for Rg, about 4.4
  and 1.8 times the mean error. Its series were not read. The test above was
  tried on synthetic campaigns only, and an earlier form of it, by each run's
  95% interval, was dropped because it could not tell a good rule from a bad
  one there.

### What it does not do

A state never visited and a relaxation as long as the run look like a settled
run, and no check on one run shows them. A run whose equilibration is longer
than its first fifth keeps part of it in the check and may be withheld for it.
Of the 1500 runs of the first paragraph that are given an error, 52% hold the
truth in the 95% interval without the rule and 58% with it. The error of one
run stays one within that run, and the package is to say so in those words.

### The ten runs of V5r, read first

**Read 2026-12-23**, after the section above was on GitHub, with
`v5r_slow_check.py` and version 2.6.1. **Not stopped**, and no evidence for
the rule. Of the 13 errors given (RMSD in 5 runs, Rg in 8) it withholds 9.
Their average square is 20.9 and that of the 4 it keeps 19.8: on these runs
the errors it keeps are as wrong as those it withholds, so it did not tell
them apart. It gives fewer.

### Result on the registered set

**Counted 2026-12-23** with the rule in the package, before the held-out set
was read. Every study is in
[`stopping-calibration-slow-registered.json`](stopping-calibration-slow-registered.json)
and, without the rule on the same seeds, in
[`stopping-calibration-slow-baseline-registered.json`](stopping-calibration-slow-baseline-registered.json).
Every claim holds.

What does not hold, first:

- **Where a run relaxes slowly or never leaves one state, every error still
  given is wrong**: 0 of 381 slow transients of one run, 0 of 56 of three
  replicas, and 0 of 22 and 0 of 15 two-state studies hold the truth within
  two errors. The rule makes such errors fewer, not right.
- **In the case it was made for the gain is small**: `fast_and_slow_one_run`
  holds the truth within two errors in 74.8%, from 73.0%, and ends determined
  as often.
- The precision of `transient_three_replicas` misses its floor with the rule
  or without it (92.7% against 92.8%). It decides nothing, as registered.

| Case | Determined, without | With | Within 1 / 2 errors, without | With | Floors, with | Holds | Outside 2 errors, without | With |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 1000 of 1000 (100.0%) | 65.0% / 93.0% | 65.1% / 93.0% | 62.4%, 92.8% | yes | 70 | 70 |
| `fast_three_replicas` | 988 of 1000 (98.8%) | 987 of 1000 (98.7%) | 72.0% / 95.4% | 71.8% / 95.5% | 62.3%, 92.8% | yes | 45 | 44 |
| `slow_one_run` | 459 of 500 (91.8%) | 456 of 500 (91.2%) | 68.0% / 92.6% | 68.4% / 92.5% | 59.6%, 91.5% | yes | 34 | 34 |
| `slow_three_replicas` | 273 of 500 (54.6%) | 271 of 500 (54.2%) | 67.8% / 93.0% | 67.5% / 93.0% | 57.0%, 90.4% | yes | 19 | 19 |
| `transient_three_replicas` | 980 of 1000 (98.0%) | 973 of 1000 (97.3%) | 66.9% / 92.7% | 66.5% / 92.7% | 62.3%, 92.8% | no | 72 | 71 |
| `two_states_one_start` | 31 of 500 (6.2%) | 22 of 500 (4.4%) | 0.0% / 0.0% | 0.0% / 0.0% | 28.6%, 77.7% | no | 31 | 22 |
| `two_states_drawn_starts` | 31 of 500 (6.2%) | 15 of 500 (3.0%) | 0.0% / 0.0% | 0.0% / 0.0% | 20.2%, 73.9% | no | 31 | 15 |
| `slow_transient_one_run` | 997 of 1000 (99.7%) | 381 of 1000 (38.1%) | 0.3% / 1.5% | 0.0% / 0.0% | 58.7%, 91.2% | no | 982 | 381 |
| `slow_transient_three_replicas` | 945 of 1000 (94.5%) | 56 of 1000 (5.6%) | 0.3% / 1.6% | 0.0% / 0.0% | 43.4%, 84.3% | no | 930 | 56 |
| `fast_and_slow_one_run` | 488 of 500 (97.6%) | 488 of 500 (97.6%) | 42.2% / 73.0% | 44.1% / 74.8% | 59.8%, 91.7% | no | 132 | 123 |

- Claim 3: 381 studies of the slow transient are determined with the truth
  outside two errors, from 982.
- Claim 4: the check withholds 75, 8 and 4 fast series and 84, 4 and 2 slow of
  500 at 50, 100 and 250 times the inefficiency, from 73, 7 and 3 and 80, 4
  and 2. `slow_three_replicas` ends determined in 2 studies fewer.
- Claim 5: 74.8% within two errors, over the 68.9% asked.
- Claim 6: the 51 corpus cases give the verdicts they gave.
- Claim 7: with 20 or 50 formations expected, an error is given from 10 in
  93.3% to 100% of runs, and 90.8% to 93.7% of those hold the truth.

### Result on the held-out set

**Counted 2026-12-23**, after every claim held above. Every study is in
[`stopping-calibration-slow-heldout.json`](stopping-calibration-slow-heldout.json)
and
[`stopping-calibration-slow-baseline-heldout.json`](stopping-calibration-slow-baseline-heldout.json).
**Every claim holds again, so by the registration both are adopted.** On the
ten real runs of V5r the rule did not tell wrong errors from right ones: by the
registration it is adopted for giving fewer wrong errors, not for making those
given right. (**Superseded for the check alone by the decision of 2026-12-24,
below**, which overrules that adoption and gives its reasons; the formations
stand.)

What does not hold, first: every error still given is wrong for 404 slow
transients of one run, 51 of three replicas, and 22 and 6 two-state studies; and
the new case holds the truth within two errors in 74.8%, from 70.7%.

| Case | Determined, without | With | Within 1 / 2 errors, without | With | Floors, with | Holds | Outside 2 errors, without | With |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 999 of 1000 (99.9%) | 998 of 1000 (99.8%) | 65.4% / 93.5% | 65.6% / 93.7% | 62.4%, 92.8% | yes | 65 | 63 |
| `fast_three_replicas` | 992 of 1000 (99.2%) | 994 of 1000 (99.4%) | 68.6% / 95.2% | 69.0% / 95.2% | 62.4%, 92.8% | yes | 48 | 48 |
| `slow_one_run` | 468 of 500 (93.6%) | 468 of 500 (93.6%) | 67.9% / 91.9% | 67.9% / 92.3% | 59.7%, 91.6% | yes | 38 | 36 |
| `slow_three_replicas` | 265 of 500 (53.0%) | 263 of 500 (52.6%) | 68.3% / 92.8% | 68.8% / 93.2% | 56.8%, 90.3% | yes | 19 | 18 |
| `transient_three_replicas` | 981 of 1000 (98.1%) | 979 of 1000 (97.9%) | 67.2% / 93.0% | 68.1% / 93.9% | 62.3%, 92.8% | yes | 69 | 60 |
| `two_states_one_start` | 27 of 500 (5.4%) | 22 of 500 (4.4%) | 0.0% / 0.0% | 0.0% / 0.0% | 28.6%, 77.7% | no | 27 | 22 |
| `two_states_drawn_starts` | 16 of 500 (3.2%) | 6 of 500 (1.2%) | 0.0% / 0.0% | 0.0% / 0.0% | too few to judge | no | 16 | 6 |
| `slow_transient_one_run` | 993 of 1000 (99.3%) | 404 of 1000 (40.4%) | 0.8% / 2.3% | 0.0% / 0.0% | 59.0%, 91.3% | no | 970 | 404 |
| `slow_transient_three_replicas` | 955 of 1000 (95.5%) | 51 of 1000 (5.1%) | 0.4% / 1.7% | 0.0% / 0.0% | 42.2%, 83.8% | no | 939 | 51 |
| `fast_and_slow_one_run` | 492 of 500 (98.4%) | 481 of 500 (96.2%) | 44.9% / 70.7% | 48.4% / 74.8% | 59.8%, 91.6% | no | 144 | 121 |

- Claim 3: 404 studies outside two errors, from 970.
- Claim 4: 67, 12 and 3 fast series and 71, 12 and 4 slow, from 62, 10 and 1
  and 66, 11 and 3. `slow_three_replicas` ends determined in 2 studies fewer.
- Claim 5: 74.8% within two errors, over the 66.6% asked.
- Claim 7: given from 10 in 92.6% to 100% of runs, and 91.6% to 94.6% of those
  hold the truth.

### Found after the counts: what a long equilibration costs

Not registered, and no claim is judged by it. A run whose equilibration
reaches past its first fifth keeps the rest of it in the check. On 400
series of each kind (2000 frames, noise of inefficiency 10, a start `A`
spreads away relaxing with a time constant of `T` of the run), the share given
an error without the rule, and withheld by it:

| A | T | Given without | Held the truth in 95% | Withheld by the rule | Of those, would have held |
|---|---|---|---|---|---|
| 3 | 6% | 99.5% | 94% | 0.5% | all |
| 3 | 10% | 98.8% | 93% | 3.2% | 92% |
| 3 | 15% | 95.5% | 84% | 23.2% | 90% |
| 10 | 6% | 99.2% | 94% | 1.0% | 75% |
| 10 | 10% | 97.8% | 93% | 56.5% | 96% |
| 10 | 15% | 97.0% | 76% | 97.0% | 76% |
| 30 | 6% | 98.8% | 92% | 21.5% | 92% |
| 30 | 10% | 98.8% | 88% | 98.8% | 88% |
| 30 | 15% | 93.8% | 63% | 93.8% | 63% |

At 1% and 3% of the run it withholds at most 1%. An RMSD starts at 0, often ten
spreads or more from its equilibrium value, so a run about ten times its
relaxation time can lose an error that was fair. At `A` = 10 and `T` = 10% the
errors still given hold the truth in 88%, from 93%. The message says
that a long equilibration can be the cause, and the remedy is a longer run: in a
separate count of 150 runs each, of 20 relaxation times (4000 frames), 146 and
142 of those starting 10 and 30 spreads away were given an error. The rule was
not changed for this: another would be another registration.

### The counted studies

Every study of the four counts is in four files beside this one:

| File | SHA-256 |
|---|---|
| `stopping-calibration-slow-registered.json` | `0ee504c653f3f4a7ad8fb550c2dd9e0bd37d1238f6f744b4e50d8c1611713f97` |
| `stopping-calibration-slow-baseline-registered.json` | `333419f70752aeec83d2162f1eff1435ed992445a52e42e4899db0216f6b21ce` |
| `stopping-calibration-slow-heldout.json` | `474fe30fa537c0cc8d8eaf926b38a5448c6012c5a2ca782cfc933aaff56b8245` |
| `stopping-calibration-slow-baseline-heldout.json` | `052c3ff2c31e7ccc9b93f44e0327a83d6959c2b521ab96cb752342f0502683d6` |

The tables above are read from them, and the `--occupancies` counts from the
same run of `fastmdxplora.validation.stopping_calibration`.

### Decided 2026-12-24: the formations are adopted, the check is not

By the registration both are adopted. The check is not, for the reason below.

**Adopted: an occupancy's error from 10 formations seen** (claim 7, which held
on both sets), and, with it, a sentence beside every error read from one run
saying what such an error does not see. The sentence is the package's words
for the paragraph above, "What it does not do", and it is given in the report,
the convergence section, the slides, the GUI, the comparison of runs and the
guidance the AI apps read.

**Not adopted: the check for slow motions** (`SLOW_MOTION_LIMIT` 3.32, the
four slowest cosine waves). Its claims held, so by the registration it would
have been adopted. This departs from the registration, for a cost found after
the counts and not registered: it withholds fair errors of long
equilibrations. In the table above, a start ten spreads away relaxing over a
tenth of the run loses its error in 56.5% of runs, and 96% of those errors
would have held the truth. An RMSD starts at 0, usually many spreads from its
equilibrium value, so a run only about ten times its equilibration time falls
in that row; where the equilibration is 1% or 3% of the run, the check
withholds at most 1%.

What is given up by it: with the check, slow transients of one run given an
error that misses the truth fall from 982 to 381 of 1000 on the registered set
and from 970 to 404 on the held-out set, and of three replicas from 930 to 56
and from 939 to 51. Without it they stay as they were.
V5r's ten real runs do not decide between the two: the average square was 19.8
over the 4 errors the check left and 20.9 over the 9 it withheld.

No mean and no mean's error changes, and `MEAN_RULES` stays 5; occupancies
seen to form fewer than 10 times lose their error. Whether a run's start was
an equilibration or a slow motion is still to be told apart, by a check with a
registration of its own, written before anything is counted for it.

## A fifth remedy: whether the run had arrived

**Registered 2026-12-29, before it is in the package and before the counts below.**
The decision on the late jump (the question set apart below) was made that day, and
nothing was counted before it. What had been computed by then is under "Disclosed".

**A series trapped in one state is given an error.** The start of a mean is
chosen where the most independent samples remain. For a series that changes
state once or twice, that is just after a change: the changes are left out, what
remains hardly moves, and its error is many times too small. A series of 0 and 1,
each held half the time, with 2 formations of state 1 expected in 2,000 frames:
about a third of runs are given an error, and none holds the truth.

The frames left out tell this from a gradual equilibration, which has arrived at
the mean by the time the start is reached. A series that changed state there was
somewhere else until then.

**They do not tell it from a run that reaches its true state by one jump.** A
protein that folds a third of the way in and stays folded looks, in one run, like
one trapped after a jump. Both lose the error. That takes fair errors, from
about a fifth of the run on. In trial counts: at most a tenth of them for a jump
in the first tenth of the run, 1% to 65% at a fifth, 22% to 94% at 30% (below). How
often a real run arrives so is not known. Only runs from different starts tell the
two apart, and the message must say so.

> **Is that cost accepted?** Yes, decided 2026-12-29, before the counts. It is
> accepted as tabled below, and is not a reason to reject the rule after them.

### The rule

For a mean that would be given with standard error `SE` (as recorded, before
Student's t) over the `m = n - d` frames after `d` left out, with `d` 8 or more: take
the last `w = floor(d / 4)` of the frames left out, and `V = SE^2 m`, the long-run
variance the error implies. The mean is withheld where the mean of those `w`
frames differs from the mean of the `m` by more than `8 sqrt(V/w + V/m)`.

It only withholds, and comes after every check there is now, under
`analysis.sampling.correlation_unresolved`. `MEAN_RULES` becomes 6. It is judged
on each run's own series. In replicas, whose means are taken again from the start
they share (`simulation.stopping.share_the_start`), `d` and `SE` are each run's own,
taken from that start, and `simulation.stopping.judge` treats a run withheld for
it as any run withheld under that code: not yet a measurement, more production
asked for.

[`arrival_rows.py`](arrival_rows.py) holds the rule and every single series
below. Where it and these words differ, it is what is registered.

### What is counted

- **58 single series** at 500, 2,000 and 10,000 frames, with noise of inefficiency
  10 and of 39: 1,000 runs each, indices 0 to 999 (registered) and 1000 to 1999
  (held out). An error holds where the true mean is within 1.96 `SE`; it is called
  fair below, and one that does not wrong. The true mean is the process's; for
  `jump at`, which has none, the run's expected one; for `arrives by a jump`, the
  state arrived at.
- **The ten cases, the withholding check and the corpus**, with the rule and
  without it on the same seeds. Registered set as in the fourth remedy. Held-out
  set, none of it read: indices 5000 to 5999 (2500 to 2999 for the cases of 500 of
  the first seven), 3000 to 3999 for the two slow transients, 1000 to 1499 for
  `fast_and_slow_one_run`, 2000 to 2499 for the withholding check.

### What counts as passing

Each on the registered set; then, if all hold, each on the held-out set. Claims 1
and 2 are for each row, length and noise named, wherever 100 or more of the errors
in question are given without the rule.

1. **Fair errors stay.** With the rule, at least 98% of the fair errors are still
   given at 500 and 2,000 frames and at least 95% at 10,000, for: the noise alone;
   equilibrations of 3, 10 and 30 spreads relaxing over 3%, 6% and 10% of the run;
   the four ringing ones; and states held half the time with 20 and 50 formations.
   At least 80% for a run that arrives by a jump of 5 or 10 spreads at 5% or 10%
   of it. This records a guarantee more than it tests one: on trial counts almost
   every row lost none, and the worst, a jump of 10 spreads at 10%, lost a tenth.
2. **Wrong errors of a trapped series go.** With the rule, at most 30% of the wrong
   errors are still given for states held half the time with 1 and 2 formations,
   and for the noise with one jump of 5 spreads half way.
3. The stated precision holds for `fast_one_run`, `fast_three_replicas`,
   `slow_one_run` and `slow_three_replicas`, by the floors above.
4. 90% or more end determined for `fast_three_replicas`, `slow_one_run` and
   `transient_three_replicas`; `slow_three_replicas` ends determined in at most 25
   fewer of 500; the withholding check counts at most 10 more of 500 withheld at
   50, 100 and 250 times the inefficiency, in each of the six rows.
5. Of the two-state cases, neither has more studies determined with the truth
   outside two errors than without the rule.
6. The verdicts of the 51 corpus cases are unchanged.

### What would make us not adopt it

Any claim failing on either set. The 8, the quarter and the 8 frames are not changed after a count is read;
another rule would be another registration. V5r's ten runs are not used, to choose
it or to test it: they have been read. Both results are reported, what fails
first, with every row.

### Disclosed before registration

- **This is the third form tried on these kinds of series,** and claims 1 and 2 are
  set knowing its results. They confirm a rule already chosen; what they add is
  fresh seeds and the held-out set.
- **The form before it** kept the fourth remedy's waves and gave the error back
  where one fitted exponential explained them. It was written up as a
  registration, never published, and withdrawn after two reviews. It also withheld
  most slow relaxations. But it took 39% and 67% of the errors of equilibrations 10
  and 30 spreads away over a tenth of the run at 10,000 frames, and up to nearly
  all of those of ringing ones over a tenth of it: the cost for which the fourth
  was not adopted.
- **Limits of 3, 5 and 8, and an eighth in place of the quarter, were compared** on
  27 rows at three lengths (120 or 250 runs each). At 3 and 5 it caught a few more
  wrong errors and took errors from equilibrations 30 spreads away at 10,000 frames
  (from 93% given to 7% and 59%). 8 was chosen for that. That comparison also
  asked the waves of the frames averaged to be under 3.32, which this rule does
  not; a reviewer repeated it for that row without: from 88% to 10%, 61% and 88%.
- **This form, on every row,** with other seeds, at every length and both noises
  (300 runs; 150 at 10,000 frames), and by a reviewer on 22 rows (1,000 runs). At
  inefficiency 39 the rows of claims 1 and 2 read as at 10, but at 500 frames only
  about 1 run in 25 is given an error, so most rows of claim 1 fall under its 100
  there. Runs given an error, and of those the share holding the truth, at
  inefficiency 10:

  | Row | 500 frames, without | with | 2,000, without | with | 10,000, without | with |
  |---|---|---|---|---|---|---|
  | noise alone | 87% / 94% | 87% / 94% | 99% / 95% | 99% / 95% | 99% / 94% | 99% / 94% |
  | 3 away, over 10% | 69% / 88% | 69% / 88% | 99% / 92% | 99% / 92% | 95% / 89% | 95% / 89% |
  | 10 away, over 10% | 92% / 83% | 92% / 83% | 100% / 87% | 100% / 87% | 95% / 83% | 95% / 83% |
  | 30 away, over 10% | 75% / 84% | 75% / 84% | 97% / 87% | 97% / 87% | 92% / 80% | 92% / 80% |
  | 30 away, over 15% | 58% / 62% | 58% / 62% | 95% / 58% | 94% / 59% | 71% / 17% | 50% / 19% |
  | ringing, 10 away, 10% | 93% / 86% | 93% / 86% | 96% / 85% | 96% / 85% | 93% / 91% | 93% / 91% |
  | ringing, 30 away, 10% | 78% / 86% | 78% / 86% | 99% / 92% | 99% / 92% | 99% / 91% | 97% / 91% |
  | stretched, 10 away, 10% | 72% / 9% | 72% / 9% | 91% / 0% | 91% / 0% | 46% / 0% | 46% / 0% |
  | 3 away, over 30% | 77% / 46% | 77% / 46% | 92% / 25% | 92% / 25% | 49% / 1% | 49% / 1% |
  | 3 away, over 50% | 66% / 6% | 66% / 6% | 87% / 2% | 87% / 2% | 35% / 0% | 35% / 0% |
  | slow mode, a fifth of the run | 60% / 59% | 60% / 59% | 81% / 44% | 81% / 44% | 77% / 47% | 75% / 48% |
  | one jump of 5, half way | 78% / 0% | 11% / 0% | 100% / 0% | 9% / 0% | 99% / 0% | 0% |
  | half, 1 formation | 46% / 0% | 8% / 0% | 42% / 0% | 7% / 0% | 41% / 0% | 2% / 0% |
  | half, 2 formations | 33% / 0% | 6% / 0% | 32% / 0% | 6% / 0% | 33% / 0% | 5% / 0% |
  | half, 5 formations | 12% / 3% | 5% / 7% | 11% / 6% | 5% / 12% | 11% / 0% | 3% / 0% |
  | half, 20 formations | 79% / 89% | 79% / 90% | 78% / 91% | 78% / 91% | 82% / 90% | 82% / 90% |
  | 10% of the time, 2 formations | 48% / 20% | 30% / 27% | 52% / 20% | 32% / 29% | 45% / 16% | 21% / 29% |
  | noise, 2 apart, 2 formations | 27% / 6% | 26% / 6% | 51% / 3% | 47% / 4% | 55% / 5% | 38% / 7% |
  | noise, 5 apart, 2 formations | 26% / 0% | 14% / 0% | 34% / 0% | 17% / 0% | 40% / 0% | 19% / 0% |

  Of the fair errors of a run that arrives by one jump, the share withheld:

  | Jump, and when | 500 frames, inefficiency 10 | 39 | 2,000, 10 | 39 | 10,000, 10 | 39 |
  |---|---|---|---|---|---|---|
  | 5 spreads, at 5% | 0% | few | 0% | 0% | 1% | 0% |
  | 5 spreads, at 10% | 0% | 0% | 0% | 0% | 1% | 0% |
  | 5 spreads, at 20% | 7% | 3% | 2% | 9% | 6% | 1% |
  | 5 spreads, at 30% | 45% | 62% | 22% | 48% | 68% | 35% |
  | 10 spreads, at 5% | 0% | 2% | 0% | 1% | 1% | 1% |
  | 10 spreads, at 10% | 5% | 0% | 1% | 10% | 2% | 0% |
  | 10 spreads, at 20% | 55% | 64% | 10% | 65% | 25% | 10% |
  | 10 spreads, at 30% | 86% | 93% | 57% | 94% | 85% | 59% |

- **Left out of claim 1, and why:** equilibrations over 15% of the run. At 30
  spreads and 10,000 frames the rule takes about a tenth to a fifth of the fair
  errors, and with noise of inefficiency 10 only about one error in five is fair
  there.
- None of the ten cases, the withholding check or the corpus has been read with it.

### What it does not do

- **It takes fair errors where a run reached its state by one late jump** (above).
- **It does not mend a slow relaxation.** A start 3 spreads away relaxing over half
  the run is given an error as often as before, nearly always wrong. Every form
  tried that caught these also took fair errors from ordinary equilibrations.
- **It does not mend a slow motion** that comes and goes.
- **States closer than a few spreads of the noise** are hardly caught: at 2 apart,
  92% to 98% of the wrong errors stay at 2,000 frames; at 5 apart, about half.
- **A state held 5% or 10% of the time,** seen a few times, keeps about half its
  wrong errors, and there the rule takes up to a fifth of the fair ones.
- A state never visited shows in no check on one run. The sentence said beside
  every error of one run stays.

### Result on the registered set

**Counted 2026-12-30,** after the section above was on GitHub and before the
held-out set was read. **Every claim holds.**

What does not hold, first:

- **Slow relaxations are untouched, as registered:** all 982 false errors of
  `slow_transient_one_run` and all 930 of `slow_transient_three_replicas` stay.
- **Every error still given to a two-state study is wrong** (24 and 21 studies).
  The rule makes them fewer, from 31 and 31.
- The precision of `transient_three_replicas` misses its floor with the rule and
  without it (92.65% against 92.79%). No claim is made of it.
- **Fair errors are lost where a run arrives by one late jump,** as accepted, and
  slightly past the ranges tabled there: up to 67% at a fifth of the run (69% held
  out; 65% was tabled) and up to 95% at 30% (97%; 94%).
- `fast_and_slow_one_run` holds the truth within two errors in 73.0%, as without the
  rule. No claim is made of it.

| Case | Determined, without | With | Within 1 / 2 errors, without | With | Floors, with | Holds | Outside 2 errors, without | With |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 1000 of 1000 (100.0%) | 65.0% / 93.0% | 65.0% / 93.0% | 62.4%, 92.8% | yes | 70 | 70 |
| `fast_three_replicas` | 988 of 1000 (98.8%) | 988 of 1000 (98.8%) | 72.0% / 95.4% | 72.0% / 95.4% | 62.3%, 92.8% | yes | 45 | 45 |
| `slow_one_run` | 459 of 500 (91.8%) | 459 of 500 (91.8%) | 68.0% / 92.6% | 68.0% / 92.6% | 59.6%, 91.6% | yes | 34 | 34 |
| `slow_three_replicas` | 273 of 500 (54.6%) | 273 of 500 (54.6%) | 67.8% / 93.0% | 67.8% / 93.0% | 57.0%, 90.4% | yes | 19 | 19 |
| `transient_three_replicas` | 980 of 1000 (98.0%) | 980 of 1000 (98.0%) | 66.9% / 92.7% | 66.9% / 92.7% | 62.3%, 92.8% | no | 72 | 72 |
| `two_states_one_start` | 31 of 500 (6.2%) | 24 of 500 (4.8%) | 0.0% / 0.0% | 0.0% / 0.0% | 30.3%, 78.4% | no | 31 | 24 |
| `two_states_drawn_starts` | 31 of 500 (6.2%) | 21 of 500 (4.2%) | 0.0% / 0.0% | 0.0% / 0.0% | 27.6%, 77.3% | no | 31 | 21 |
| `slow_transient_one_run` | 997 of 1000 (99.7%) | 997 of 1000 (99.7%) | 0.3% / 1.5% | 0.3% / 1.5% | 62.4%, 92.8% | no | 982 | 982 |
| `slow_transient_three_replicas` | 945 of 1000 (94.5%) | 945 of 1000 (94.5%) | 0.3% / 1.6% | 0.3% / 1.6% | 62.2%, 92.7% | no | 930 | 930 |
| `fast_and_slow_one_run` | 488 of 500 (97.6%) | 488 of 500 (97.6%) | 42.2% / 73.0% | 42.4% / 73.0% | 59.8%, 91.7% | no | 132 | 132 |

- Claims 1 and 2: 122 of the 138 rows, lengths and noises had 100 of the errors in
  question, and all 122 pass. The least of the fair errors still given is 99.2%
  (ringing, 30 spreads away, 10,000 frames; at least 95% claimed) and, for a run
  arriving by a jump by a tenth of it, 93.8% (at least 80%). The most of the wrong
  errors still given is 21.9% (states held half the time, 2 formations; at most 30%).
- Claim 3: the four floors hold.
- Claim 4: 98.8%, 91.8% and 98.0% end determined; `slow_three_replicas` 273, as
  without the rule; at 50, 100 and 250 times the inefficiency the withholding check
  counts the same in all six rows.
- Claim 5: 24 and 21 two-state studies determined with the truth outside two errors,
  from 31 and 31.
- Claim 6: the 51 corpus cases give the verdicts they gave.

### Result on the held-out set

**Counted 2026-12-30,** after every claim held above. **Every claim holds again, so by
the registration the rule passes** (`MEAN_RULES` 6). Whether it is adopted was asked once
more, with "Found after the counts" below: those costs were not known when that of the
late jump was accepted.

**Adopted 2026-12-31,** those costs known.

What does not hold, first: 975 and 927 slow transients are still given a wrong
error, the same as without the rule; all 30 and 11 two-state studies still given
an error are wrong, from 39 and 21; and `fast_and_slow_one_run` holds the truth
within two errors in 70.0%, as without the rule.

| Case | Determined, without | With | Within 1 / 2 errors, without | With | Floors, with | Holds | Outside 2 errors, without | With |
|---|---|---|---|---|---|---|---|---|
| `fast_one_run` | 1000 of 1000 (100.0%) | 1000 of 1000 (100.0%) | 66.4% / 93.1% | 66.4% / 93.1% | 62.4%, 92.8% | yes | 69 | 69 |
| `fast_three_replicas` | 987 of 1000 (98.7%) | 987 of 1000 (98.7%) | 68.7% / 95.4% | 68.7% / 95.4% | 62.3%, 92.8% | yes | 45 | 45 |
| `slow_one_run` | 472 of 500 (94.4%) | 472 of 500 (94.4%) | 68.0% / 91.7% | 68.0% / 91.7% | 59.7%, 91.6% | yes | 39 | 39 |
| `slow_three_replicas` | 279 of 500 (55.8%) | 279 of 500 (55.8%) | 67.0% / 94.6% | 67.0% / 94.6% | 57.1%, 90.5% | yes | 15 | 15 |
| `transient_three_replicas` | 986 of 1000 (98.6%) | 986 of 1000 (98.6%) | 67.1% / 95.0% | 67.1% / 95.0% | 62.3%, 92.8% | yes | 49 | 49 |
| `two_states_one_start` | 39 of 500 (7.8%) | 30 of 500 (6.0%) | 0.0% / 0.0% | 0.0% / 0.0% | 34.3%, 80.2% | no | 39 | 30 |
| `two_states_drawn_starts` | 21 of 500 (4.2%) | 11 of 500 (2.2%) | 0.0% / 0.0% | 0.0% / 0.0% | 12.1%, 70.3% | no | 21 | 11 |
| `slow_transient_one_run` | 994 of 1000 (99.4%) | 994 of 1000 (99.4%) | 0.1% / 1.9% | 0.1% / 1.9% | 62.4%, 92.8% | no | 975 | 975 |
| `slow_transient_three_replicas` | 949 of 1000 (94.9%) | 949 of 1000 (94.9%) | 0.3% / 2.3% | 0.3% / 2.3% | 62.2%, 92.7% | no | 927 | 927 |
| `fast_and_slow_one_run` | 494 of 500 (98.8%) | 494 of 500 (98.8%) | 41.3% / 70.0% | 41.3% / 70.0% | 59.9%, 91.7% | no | 148 | 148 |

- Claims 1 and 2: 122 of 138 judged, and all pass. The least of the fair errors still
  given is 99.1%, and 93.1% for a run arriving by a jump by a tenth of it; the most
  of the wrong ones 22.3%.
- Claim 3: the four floors hold; the nearest is `slow_one_run`, 91.7% against 91.6%,
  the same without the rule.
- Claim 4: 98.7%, 94.4% and 98.6% end determined; `slow_three_replicas` 279, as
  without; the withholding check the same in all six rows.
- Claim 5: 30 and 11, from 39 and 21.
- Claim 6 has one set of cases, and was judged above.

### Every row of both sets

The share of the errors given without the rule that are still given with it, over the
three lengths and two noises: the least and the most, wherever 100 or more of the
errors in question are given without the rule ("few" where none has as many).

| Row | Fair errors still given, registered | held out | Wrong errors still given, registered | held out |
|---|---|---|---|---|
| noise alone | 100% | 100% | few | few |
| equilibration 3 T3 | 100% | 100% | few | few |
| equilibration 3 T6 | 100% | 100% | few | few |
| equilibration 3 T10 | 100% | 100% | 100% | 100% |
| equilibration 3 T15 | 100% | 100% | 100% | 100% |
| equilibration 10 T3 | 100% | 100% | few | few |
| equilibration 10 T6 | 100% | 100% | 100% | 100% |
| equilibration 10 T10 | 100% | 100% | 100% | 100% |
| equilibration 10 T15 | 100% | 100% | 100% | 100% |
| equilibration 30 T3 | 100% | 100% | 100% | 100% |
| equilibration 30 T6 | 100% | 100% | 100% | 100% |
| equilibration 30 T10 | 100% | 100% | 100% | 99% to 100% |
| equilibration 30 T15 | 90% to 100% | 88% to 100% | 83% to 100% | 81% to 100% |
| ringing 10 T6 | 100% | 100% | few | few |
| ringing 10 T10 | 100% | 100% | 100% | 100% |
| ringing 30 T6 | 100% | 100% | 100% | 100% |
| ringing 30 T10 | 99% to 100% | 99% to 100% | 100% | 100% |
| stretched 10 T3 | 100% | 100% | 100% | 100% |
| stretched 10 T10 | few | few | 100% | 100% |
| transient 3 T30 | 100% | 100% | 100% | 100% |
| transient 3 T50 | few | few | 100% | 100% |
| transient 3 T100 | few | few | 100% | 100% |
| transient 10 T30 | few | few | 75% to 100% | 78% to 100% |
| slow mode 1/20 | 100% | 100% | 98% to 100% | 98% to 100% |
| slow mode 1/10 | 100% | 100% | 97% to 100% | 97% to 100% |
| slow mode 1/5 | 99% to 100% | 99% to 100% | 96% to 100% | 98% to 100% |
| slow mode 1/1 | 100% | 100% | 99% to 100% | 100% |
| jump at 0.5 | few | few | 1% to 14% | 2% to 14% |
| jump at 0.8 | few | few | few | few |
| states half F1 | few | few | 11% to 16% | 12% to 15% |
| states half F2 | few | few | 16% to 22% | 17% to 22% |
| states half F5 | few | few | 33% to 50% | 38% |
| states half F10 | 100% | 100% | few | few |
| states half F20 | 100% | 100% | few | few |
| states half F50 | 100% | 100% | few | few |
| states 5% F2 | 88% to 92% | 88% to 94% | 57% to 62% | 56% to 65% |
| states 5% F5 | 99% | 98% to 99% | 63% to 77% | 64% to 71% |
| states 10% F2 | few | few | 43% to 49% | 40% to 53% |
| states 10% F5 | 98% to 99% | 99% to 100% | 52% to 65% | 54% to 65% |
| states 90% F2 | few | few | 45% to 52% | 45% to 54% |
| states 90% F5 | 99% | 99% | 55% to 65% | 54% to 67% |
| noisy states 1 apart F2 | 100% | 100% | 86% to 100% | 90% to 100% |
| noisy states 1 apart F5 | 100% | 100% | 93% to 100% | 93% to 100% |
| noisy states 1 apart F20 | 100% | 100% | 100% | few |
| noisy states 2 apart F2 | few | few | 62% to 98% | 63% to 99% |
| noisy states 2 apart F5 | 100% | 100% | 83% to 98% | 81% to 100% |
| noisy states 2 apart F20 | 100% | 100% | 100% | few |
| noisy states 5 apart F2 | few | few | 35% to 64% | 39% to 61% |
| noisy states 5 apart F5 | few | few | 50% to 62% | 56% to 70% |
| noisy states 5 apart F20 | 100% | 100% | few | few |
| arrives by a jump of 5 at 5% | 99% to 100% | 100% | few | few |
| arrives by a jump of 5 at 10% | 99% to 100% | 99% to 100% | 100% | 100% |
| arrives by a jump of 5 at 20% | 90% to 97% | 90% to 98% | 93% | 90% to 94% |
| arrives by a jump of 5 at 30% | 30% to 72% | 31% to 74% | 63% to 66% | 69% |
| arrives by a jump of 10 at 5% | 98% to 100% | 98% to 100% | 98% | 99% |
| arrives by a jump of 10 at 10% | 94% to 100% | 93% to 100% | few | few |
| arrives by a jump of 10 at 20% | 33% to 90% | 31% to 88% | few | 64% |
| arrives by a jump of 10 at 30% | 5% to 44% | 3% to 42% | few | few |

### Found after the counts: other fair errors that it takes

Not registered, and no claim is judged by it; found by the reviewers of this section
and counted with [`arrival_after.py`](arrival_after.py) (200 runs a cell, 60 at 10,000
frames, of which as few as 27 have a fair error; noise of inefficiency 10). The registration says that a gradual equilibration
has come to the mean by the time its frames begin. That holds where it is over by about
a fifth of the run and began within about 100 spreads. Of the fair errors, the share
still given:

| Series | 500 frames | 2,000 | 10,000 |
|---|---|---|---|
| straight climb of 10 spreads over a fifth of the run | 100% | 100% | 100% |
| the same over half | 100% | 94% | 34% |
| straight climb of 30 spreads over a fifth | 95% | 98% | 100% |
| the same over 30% | 88% | 92% | 76% |
| the same over half | 52% | 32% | 9% |
| gradual change of 10 spreads around 30% | 96% | 93% | 71% |
| 5 spreads away from 20% to 30% of the run, then back | 56% | 76% | 36% |
| start 100 spreads away, relaxing over a tenth | 100% | 100% | 88% |
| start 300 spreads away, relaxing over a tenth | 94% | 91% | 11% |

So a quantity that begins hundreds of spreads from where it ends (a potential energy or
a volume from a minimised structure), a restraint released in steps inside the frames
analysed, and a ligand that leaves its pose and returns can lose an error that was
fair. The message says that the run was somewhere else, not that it jumped.

**A longer run does not by itself tell.** A run that jumps once, at frame 1,000, is
given an error in 5% of runs at 2,000 frames, 48% at 3,000, 82% at 4,000 and 98% at
6,000 and 8,000, though it never moves again: the jump is then a small part of a long
run. That error is of the state it is in. The advice puts runs from different starting
structures first and says so. Such runs are compared with each other; one that was
somewhere else just before its frames is still said to be not determined. A stopping
rule goes on in the same way, and can end determined after such a jump.

**Not judged by the rule:** a reweighted mean (`analysis/reweight.py` has checks of its
own), and the segments of a joined run, whose own record is judged as one series.

### The counted studies

"With" is the package from its commit "Withhold a mean before whose frames the run was
somewhere else", "without" the one before it (`batch-1243`). `arrival_rows.py` counts
"without" by the package's own mean, so it repeats that column only on a version whose
`MEAN_RULES` is 5.

| File | SHA-256 |
|---|---|
| `stopping-calibration-arrival-registered.json` | `d5c66a060ea3ec7d5c9d05870dcbebf6dd0700fc6b3a7a39f83e8dbc8de89f6f` |
| `stopping-calibration-arrival-baseline-registered.json` | `9aa743bf608d2e5213c82ec0e9f159a6ffd121e75af198dbce28392241edc523` |
| `stopping-calibration-arrival-rows-registered.json` | `6b5c119fbecc419639ec18e4a60fc4027ed052b85f0fcee7eaa56009b5937c5c` |
| `stopping-calibration-arrival-heldout.json` | `69b0e41546b7bbfe3ed6e76058a2048c4797e80288de848ac921b41923677607` |
| `stopping-calibration-arrival-baseline-heldout.json` | `fa639f946d96527ed7bee89a670d14d0617945e422c2c74f6b964bd4e283b352` |
| `stopping-calibration-arrival-rows-heldout.json` | `71be6b12c27d1cbf9e2b3c4592c100aa5e0b2e4c1a1dc073679202311bfffcb9` |

The tables are read from them. The corpus is counted by
`fastmdxplora.validation.corpus`, the rows by [`arrival_rows.py`](arrival_rows.py),
and the rest by `fastmdxplora.validation.stopping_calibration`.
