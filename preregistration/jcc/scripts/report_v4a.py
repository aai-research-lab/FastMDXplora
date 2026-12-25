#!/usr/bin/env python3
"""V4-a: everything V4's registration says is reported, from the run's own
bfactor_comparison.dat and the deposited structure's secondary structure.

check_v4.py gives the registered statistic. This adds what the registration
reports either way: Pearson r, the residues counted and those missing, both
means and their ratio, and the eight largest positive deviations (simulated
minus implied RMSF) with the secondary structure the deposited file's HELIX
and SHEET records give each residue.

    python report_v4a.py RUN/analysis/bfactor_comparison/bfactor_comparison.dat 1UBQ.pdb
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import pearsonr, spearmanr

FIRST, LAST = 1, 72
LOOPS_NAMED = ((8, 11), (30, 36), (46, 48))


def secondary_structure(pdb: Path) -> dict[int, str]:
    """Residue number -> 'helix' or 'strand', chain A, from HELIX and SHEET."""
    out: dict[int, str] = {}
    for line in pdb.read_text().splitlines():
        if line.startswith("HELIX ") and line[19] in "A ":
            for n in range(int(line[21:25]), int(line[33:37]) + 1):
                out[n] = "helix"
        elif line.startswith("SHEET ") and line[21] in "A ":
            for n in range(int(line[22:26]), int(line[33:37]) + 1):
                out[n] = "strand"
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dat", type=Path)
    parser.add_argument("pdb", type=Path, help="the deposited 1UBQ file")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    table = np.loadtxt(args.dat)
    residue = table[:, 0].astype(int)
    keep = (residue >= FIRST) & (residue <= LAST)
    residue, simulated, implied = residue[keep], table[keep, 1], table[keep, 2]
    missing = sorted(set(range(FIRST, LAST + 1)) - set(residue.tolist()))
    ss = secondary_structure(args.pdb)
    if not ss:
        print(f"{args.pdb}: no HELIX or SHEET records", file=sys.stderr)
        return 1

    deviation = simulated - implied
    order = [i for i in np.argsort(-deviation) if deviation[i] > 0][:8]
    largest = [{"residue": int(residue[i]), "deviation_nm": float(deviation[i]),
                "secondary_structure": ss.get(int(residue[i]), "loop"),
                "in_a_named_loop": any(a <= residue[i] <= b for a, b in LOOPS_NAMED)}
               for i in order]
    result = {
        "rho": float(spearmanr(simulated, implied).statistic),
        "r": float(pearsonr(simulated, implied).statistic),
        "residues": int(residue.size),
        "missing_residues": missing,
        "mean_simulated_nm": float(simulated.mean()),
        "mean_implied_nm": float(implied.mean()),
        "ratio_of_means": float(simulated.mean() / implied.mean()),
        "direction_as_registered": bool(simulated.mean() > implied.mean()),
        "largest_positive_deviations": largest,
        "in_secondary_structure": sum(d["secondary_structure"] != "loop" for d in largest),
    }
    for key, value in result.items():
        if key != "largest_positive_deviations":
            print(f"{key}: {value}")
    for d in largest:
        print(f"  {d['residue']:3d}  {d['deviation_nm']:+.4f} nm  {d['secondary_structure']}"
              + ("  (named loop)" if d["in_a_named_loop"] else ""))
    if args.out:
        args.out.write_text(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
