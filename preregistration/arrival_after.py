"""Counts made after the fifth remedy's, of series its registration did not name.

    python preregistration/arrival_after.py

For "Found after the counts" in ``stopping-calibration.md``. No claim is judged by
them. Fair errors given without the rule, and of those the ones still given with it;
then how often a run that jumps once, at frame 1,000, is given an error as it goes on.
"""

import math

import numpy as np

from fastmdxplora import statistics as st


def noise(rng, n, inefficiency=10):
    phi = (inefficiency - 1) / (inefficiency + 1)
    x = np.empty(n)
    e = rng.standard_normal(n) * math.sqrt(1 - phi * phi)
    x[0] = rng.standard_normal()
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return x


def ramp(a, t):
    return lambda u: a * np.clip(1 - u / t, 0, None)


def sigmoid(a, t, width=0.03):
    return lambda u: a / (1 + np.exp((u - t) / width))


def excursion(a):
    return lambda u: a * ((u >= 0.2) & (u < 0.3))


def relax(a, t):
    return lambda u: a * np.exp(-u / t)


ROWS = {
    "ramp 10 over 50%": ramp(10, 0.5), "ramp 30 over 30%": ramp(30, 0.3),
    "ramp 30 over 50%": ramp(30, 0.5), "sigmoid 10 at 30%": sigmoid(10, 0.3),
    "excursion 5, 20% to 30%": excursion(5), "relax 100 over 10%": relax(100, 0.1),
    "relax 300 over 10%": relax(300, 0.1), "ramp 10 over 20%": ramp(10, 0.2),
    "ramp 30 over 20%": ramp(30, 0.2)}


def main():
    limit = st.ARRIVED_WITHIN
    for name, shape in ROWS.items():
        for n, runs in ((500, 200), (2000, 200), (10000, 60)):
            fair = kept = 0
            for i in range(runs):
                x = noise(np.random.default_rng((771, n, i)), n) + shape(np.arange(n) / n)
                st.ARRIVED_WITHIN = 1e99
                mean, why = st.summarise(x)
                st.ARRIVED_WITHIN = limit
                if why is None and abs(mean.mean) <= 1.96 * mean.standard_error:
                    fair += 1
                    kept += st.summarise(x)[1] is None
            print(name, n, fair, kept, runs, flush=True)
    for n in (2000, 3000, 4000, 6000, 8000):
        given = 0
        for i in range(200):
            x = noise(np.random.default_rng((772, i)), n) + 5 * (np.arange(n) >= 1000)
            given += st.summarise(x)[1] is None
        print("jump at 1000, total", n, given, 200, flush=True)


if __name__ == "__main__":
    main()
