"""The single series of the fifth remedy, and its rule, as registered.

`preregistration/stopping-calibration.md`, "A fifth remedy", says what is
claimed of them. This file fixes what the words leave open: the order of
every draw, the seeds and the arithmetic. It judges the package's own means
(`statistics.mean_record`) and changes nothing in the package.

    python preregistration/arrival_rows.py registered out.json
    python preregistration/arrival_rows.py heldout out.json
"""

from __future__ import annotations

import json
import math
import sys

import numpy as np
from scipy.signal import lfilter

from fastmdxplora.statistics import mean_record

LIMIT = 8.0            # of the difference's own error
LEAST_LEFT_OUT = 8     # frames, for a quarter of them to have a mean
RUNS = 1000
SETS = {"registered": 0, "heldout": RUNS}
LENGTHS = (500, 2000, 10000)
NOISES = (9 / 11, 0.95)      # inefficiency 10 and 39 frames
BURN_IN = 2000
SEED_HEAD = 300


def arrival(x: np.ndarray, discard: int, standard_error: float) -> float:
    """How far the last quarter of the frames left out lies from the mean of
    the frames averaged, in the error of that difference. 0 where fewer than
    `LEAST_LEFT_OUT` frames were left out."""
    n, d = x.size, int(discard)
    if d < LEAST_LEFT_OUT:
        return 0.0
    w = d // 4
    v = standard_error ** 2 * (n - d)
    return abs(float(x[d - w:d].mean() - x[d:].mean())) / math.sqrt(v / w + v / (n - d))


def noise(rng: np.random.Generator, n: int, phi: float,
          burn_in: int = BURN_IN) -> np.ndarray:
    """A stationary AR(1) about 0 with a spread of 1."""
    kicks = rng.normal(0.0, math.sqrt(1.0 - phi * phi), n + burn_in)
    return lfilter([1.0], [1.0, -phi], kicks)[burn_in:]


def states(rng: np.random.Generator, n: int, share: float, formations: int) -> np.ndarray:
    """0 and 1; one uniform draw for the first state, then one geometric draw
    (support 1, 2, ...) for each stay."""
    mean_stay = {1: n * share / formations, 0: n * (1.0 - share) / formations}
    state, at, out = int(rng.random() < share), 0, np.empty(n)
    while at < n:
        stay = int(rng.geometric(min(1.0, 1.0 / mean_stay[state])))
        out[at:at + stay] = state
        state, at = 1 - state, at + stay
    return out


def _decay(a, T, shape=lambda u: np.exp(-u)):
    return lambda rng, n, phi: (noise(rng, n, phi) + a * shape(np.arange(n) / (T * n)), 0.0)


def _slow_mode(T):
    def make(rng, n, phi):
        fast = noise(rng, n, phi)
        # Ten of its own correlation times left out, so it starts stationary.
        slow = noise(rng, n, math.exp(-1.0 / (T * n)), max(BURN_IN, round(10 * T * n)))
        return math.sqrt(0.8) * fast + math.sqrt(0.2) * slow, 0.0
    return make


def _states(share, formations, apart=None):
    def make(rng, n, phi):
        if apart is None:
            return states(rng, n, share, formations), share
        fast = noise(rng, n, phi)
        return fast + apart * states(rng, n, share, formations), apart * share
    return make


def _step(at):
    """One jump of 5 half way or later, judged against the run's expected mean."""
    return lambda rng, n, phi: (noise(rng, n, phi) + 5.0 * (np.arange(n) >= at * n),
                                5.0 * (1.0 - at))


def _arrives(a, at):
    """One jump of `a` into the state it then stays in, judged against that state."""
    return lambda rng, n, phi: (noise(rng, n, phi) - a * (np.arange(n) < at * n), 0.0)


def _ringing(u):
    return np.exp(-u) * np.cos(u)


def _stretched(u):
    return np.exp(-np.sqrt(u))


#: Each row's name and its maker, which returns the series and its true mean.
#: A row's place here is in its seed: add rows at the end only.
ROWS = (
    [("noise alone", lambda rng, n, phi: (noise(rng, n, phi), 0.0))]
    + [(f"equilibration {a} T{T}", _decay(a, T / 100)) for a in (3, 10, 30)
       for T in (3, 6, 10, 15)]
    + [(f"ringing {a} T{T}", _decay(a, T / 100, _ringing)) for a in (10, 30) for T in (6, 10)]
    + [(f"stretched 10 T{T}", _decay(10, T / 100, _stretched)) for T in (3, 10)]
    + [(f"transient {a} T{T}", _decay(a, T / 100)) for a, T in ((3, 30), (3, 50), (3, 100),
                                                               (10, 30))]
    + [(f"slow mode 1/{k}", _slow_mode(1.0 / k)) for k in (20, 10, 5, 1)]
    + [("jump at 0.5", _step(0.5)), ("jump at 0.8", _step(0.8))]
    + [(f"states half F{F}", _states(0.5, F)) for F in (1, 2, 5, 10, 20, 50)]
    + [(f"states {round(100 * p)}% F{F}", _states(p, F)) for p in (0.05, 0.1, 0.9)
       for F in (2, 5)]
    + [(f"noisy states {h} apart F{F}", _states(0.5, F, h)) for h in (1, 2, 5)
       for F in (2, 5, 20)]
    + [(f"arrives by a jump of {a} at {at}%", _arrives(a, at / 100)) for a in (5, 10)
       for at in (5, 10, 20, 30)]
)


def count(first: int, runs: int, seed_head: int, *, rule=None,
          lengths=LENGTHS, noises=NOISES) -> list[dict]:
    out = []
    for n in lengths:
        for which, phi in enumerate(noises):
            for row, (name, make) in enumerate(ROWS):
                given = held = left = left_held = 0
                for i in range(first, first + runs):
                    rng = np.random.default_rng(
                        np.random.SeedSequence([seed_head, n, which, row, i]))
                    x, truth = make(rng, n, phi)
                    record = mean_record(x)
                    error = float(record.get("standard_error", math.nan))
                    if record.get("not_a_measurement") or not error > 0:
                        continue
                    holds = abs(record["mean"] - truth) <= 1.96 * error
                    given, held = given + 1, held + holds
                    if (rule or (lambda x, d, e: arrival(x, d, e) <= LIMIT))(
                            x, record["discard"], error):
                        left, left_held = left + 1, left_held + holds
                out.append({"frames": n, "inefficiency": round((1 + phi) / (1 - phi)),
                            "row": name, "runs": runs, "given": given, "hold": held,
                            "given_with": left, "hold_with": left_held})
    return out


if __name__ == "__main__":
    which, path = sys.argv[1:3]
    rows = count(SETS[which], RUNS, SEED_HEAD)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"set": which, "rows": rows}, handle, indent=1)
