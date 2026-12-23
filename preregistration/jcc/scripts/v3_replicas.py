#!/usr/bin/env python3
"""V3-2r: the metadynamics replicas of alanine dipeptide against the unbiased
reference, and the registered verdict.

    python v3_replicas.py --new RUN RUN RUN RUN --first RUN
                          --reference RUN RUN RUN RUN RUN --out v3_replicas.json

--new takes the four runs registered in V3-2r-metadynamics-replicas.md and
--first the run judged in V3 arm 2, which is reported and not tested. Basins and
free energies are those of v3_basins.py, which must lie beside this file.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import v3_basins as v3  # noqa: E402

TESTED = ("alpha-R", "beta")
LIMIT_KJ = 1.0


def compare(new, ref) -> dict:
    """The difference of two means, with Welch's 95% interval."""
    new, ref = np.asarray(new, float), np.asarray(ref, float)
    if not (np.isfinite(new).all() and np.isfinite(ref).all()):
        return {"difference_kjmol": None, "reason": "a free energy is not finite in at least one run"}
    a, b = new.var(ddof=1) / new.size, ref.var(ddof=1) / ref.size
    se = math.sqrt(a + b)
    dof = (a + b) ** 2 / (a ** 2 / (new.size - 1) + b ** 2 / (ref.size - 1)) if se else math.inf
    diff = float(new.mean() - ref.mean())
    half = float(stats.t.ppf(0.975, dof)) * se if se else 0.0
    return {"difference_kjmol": diff, "se_kjmol": se, "degrees_of_freedom": dof,
            "interval_95_kjmol": [diff - half, diff + half],
            "interval_holds_zero": diff - half <= 0.0 <= diff + half}


def summary(values) -> dict:
    v = np.asarray(values, float)
    return {"values_kjmol": v.tolist(), "mean_kjmol": float(v.mean()),
            "sd_kjmol": float(v.std(ddof=1)),
            "se_kjmol": float(v.std(ddof=1) / math.sqrt(v.size))}


def seed_of(run: Path):
    """The integrator seed a run recorded, or None."""
    import yaml
    path = run / "resolved_config.yml"
    if not path.is_file():
        return None
    return ((yaml.safe_load(path.read_text()) or {}).get("simulation") or {}).get("random_seed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--new", type=Path, nargs=4, required=True)
    parser.add_argument("--first", type=Path, required=True)
    parser.add_argument("--reference", type=Path, nargs=5, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    runs = []
    for run in [args.first, *args.new]:
        kt, _, dg, record = v3.metad(run, v3.axis_order(run), None)
        runs.append({"run": str(run), "seed": seed_of(run), "dG_kjmol": dg,
                     "surface_accepted": record.get("refused") is None,
                     "refused": record.get("refused")})
    seeds = [r["seed"] for r in runs]
    if seeds[0] != 1 or sorted(seeds[1:], key=str) != [2, 3, 4, 5]:
        raise SystemExit(f"seeds {seeds}: expected 1 for --first and 2, 3, 4, 5 for --new")
    ref_seeds = [seed_of(run) for run in args.reference]
    if sorted(ref_seeds, key=str) != [21, 22, 23, 24, 25]:
        raise SystemExit(f"reference seeds {ref_seeds}: expected 21 to 25")
    refs = [v3.reference_run(run, kt) for run in args.reference]

    basins, passed = {}, True
    for name in v3.COMPARED:
        new = [r["dG_kjmol"][name] for r in runs[1:]]
        ref = [r["dG_kjmol"][name] for r in refs]
        entry = {"new": summary(new), "all_five": summary([runs[0]["dG_kjmol"][name], *new]),
                 "reference": summary(ref), "against_reference": compare(new, ref)}
        if name in TESTED:
            centre = entry["reference"]["mean_kjmol"]
            entry["mean_within"] = abs(entry["new"]["mean_kjmol"] - centre) <= LIMIT_KJ
            entry["each_within"] = [abs(v - centre) <= LIMIT_KJ for v in new]
            entry["verdict"] = "pass" if entry["mean_within"] and all(entry["each_within"]) else "fail"
            passed = passed and entry["verdict"] == "pass"
        else:
            entry["verdict"] = "not determined"
        basins[name] = entry

    result = {"limit_kjmol": LIMIT_KJ, "runs": runs, "basins": basins,
              "verdict": "pass" if passed else "fail"}
    for name, b in basins.items():
        d = b["against_reference"]
        said = "difference not defined" if d["difference_kjmol"] is None else (
            f"difference {d['difference_kjmol']:+.3f}, 95% interval "
            f"{d['interval_95_kjmol'][0]:+.3f} to {d['interval_95_kjmol'][1]:+.3f}")
        print(f"{name:13s} new runs {' '.join(f'{v:.3f}' for v in b['new']['values_kjmol'])}  "
              f"mean {b['new']['mean_kjmol']:.3f}  SD {b['new']['sd_kjmol']:.3f}  "
              f"reference {b['reference']['mean_kjmol']:.3f}  {said}  -> {b['verdict']}")
    print("surfaces accepted:", ", ".join(f"seed {r['seed']} {'yes' if r['surface_accepted'] else 'no'}"
                                          for r in runs))
    print(f"V3-2r: {result['verdict']}")
    args.out.write_text(json.dumps(v3.clean(result), indent=2, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
