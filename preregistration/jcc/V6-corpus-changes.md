# V6: corpus changes from 2.5.7 to 2.6.1

Compared case by case: each case's name, expected response and reason
fragment, as `fastmdxplora.validation.corpus` holds them at `v2.5.7` and at
`v2.6.1`.

- **Counts:** 25 defects and 26 clean cases at both.
- **Expected responses:** none changed.
- **Renamed, same case:**
  - defect "a mean pooled over segments of a run that never settled" is now
    "... that never equilibrated";
  - clean "a mean from a run that settled, transient included" is now
    "a mean from a run that equilibrated, transient included".
- **Reason fragment changed:** "radial distribution asked for beyond half the
  box" now expects "half the cell's shortest lattice vector" where it expected
  "half the smallest box".
- **How cases are built:** `corpus.py` changed by 41 lines added and 19
  removed, in these commits:

  | Commit | Subject |
  |---|---|
  | ab8c2bda | Hold the observables in any cell and for split molecules; fix their wording |
  | b5cc8d0e | Make an error on a mean hold the truth as often as it says |
  | 6c18f897 | Say analysed, computed or determined where measured was wrong |
  | 17eef99f | Say equilibrated, converged or determined, not settled |
  | 963ec747 | Grow a box from the solute alone, by OpenMM's sizing, and prepare small solutes |
  | a998d7aa | Make help, docs and records say what the code does |

  `git diff v2.5.7 v2.6.1 -- src/fastmdxplora/validation/corpus.py` shows them.
