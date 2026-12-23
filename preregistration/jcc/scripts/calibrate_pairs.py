#!/usr/bin/env python3
"""V5r for interaction pairs: the replica calibration of one atom pair's
occupancy, with the formulas of fastmdxplora.validation.replica_calibration.

replica_calibration reads analyses that write one series per run, so it does
not reach the per-pair rows of pl_interactions.dat. This reads those rows: in
each run, the row whose kind, residue and protein and ligand atom names match,
and its occupancy and standard_error. A run without the row had the pair in no
frame: its occupancy is 0 and it states no error.

    python calibrate_pairs.py CAMPAIGN --pair hydrogen_bond:SER190:OG:N1 \
        --pair hydrophobic:VAL213:CG1:C4 --series calibration.json --out v5r.json

An atom given as * picks, among the rows that match the rest, the one pair
(kind and both atoms) with the highest occupancy averaged over the runs: a
choice made on occupancy, which the verdict does not test, and printed.

--series names the JSON that `python -m fastmdxplora.validation.replica_calibration`
wrote for the same campaign; its rmsd and rg rows are judged the same way,
from the `own_start` comparison, which applies one estimator to every run
whether or not the run chose to state its error.

Prints a table and writes the JSON. Exit 1 if a run has no pl_interactions.dat.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import chi2


def runs_in(campaign: Path) -> list[Path]:
    """The campaign's members, chosen as replica_calibration chooses them."""
    from fastmdxplora.validation.replica_calibration import _members
    members, _ = _members(campaign)
    return list(members)


def rows_of(table: Path) -> list[dict]:
    with table.open() as handle:
        return list(csv.DictReader(handle))


def matches(row: dict, kind: str, residue: str, protein_atom: str, ligand_atom: str) -> bool:
    return (row["kind"].startswith(kind) and row["residue"] == residue
            and protein_atom in ("*", row["protein_atom_name"])
            and ligand_atom in ("*", row["ligand_atom_name"]))


def not_measured(run: Path) -> dict:
    path = run / "analysis" / "pl_interactions" / "options.json"
    try:
        document = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return (document.get("findings") or {}).get("not_measured") or {}


def interval(dof: int) -> tuple[float, float]:
    """Factors for a variance ratio's 95% interval on dof degrees of freedom."""
    return dof / float(chi2.ppf(0.975, dof)), dof / float(chi2.ppf(0.025, dof))


def compare(means: list[float], errors: list[float | None]) -> dict:
    count = len(means)
    stated = [e for e in errors if e is not None and e > 0]
    out = {"means": count, "mean_of_means": float(np.mean(means)),
           "observed_spread": None, "predicted_error": None, "ratio": None,
           "ratio_interval": None, "variance_ratio": None,
           "variance_ratio_interval": None, "degrees_of_freedom": count - 1,
           "combined_mean_standard_error": None, "runs_stating_an_error": len(stated)}
    if count < 2 or not stated:
        return out
    spread = float(np.std(means, ddof=1))
    low, high = interval(count - 1)
    out["observed_spread"] = spread
    out["predicted_error"] = float(np.mean(stated))
    out["ratio"] = spread / out["predicted_error"]
    out["ratio_interval"] = [out["ratio"] * math.sqrt(low), out["ratio"] * math.sqrt(high)]
    variance = spread ** 2 / float(np.mean(np.square(stated)))
    out["variance_ratio"] = variance
    out["variance_ratio_interval"] = [variance * low, variance * high]
    out["combined_mean_standard_error"] = spread / math.sqrt(count)
    return out


def verdict(result: dict) -> str:
    if result["ratio"] is None:
        return "not determined"
    factor = 0.5 <= result["ratio"] <= 2.0
    low, high = result["variance_ratio_interval"]
    variance = low <= 1.0 <= high
    return "calibrated" if factor and variance else "not calibrated"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--pair", action="append", required=True,
                        help="kind:RESIDUE:protein_atom:ligand_atom")
    parser.add_argument("--series", type=Path, help="replica_calibration's JSON")
    parser.add_argument("--analysis", action="append", default=None,
                        help="analyses to judge from --series (default rmsd, rg)")
    parser.add_argument("--way", default="own_start")
    parser.add_argument("--replicas", type=int, default=10)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    runs = runs_in(args.campaign)
    if len(runs) != args.replicas:
        print(f"{args.campaign}: {len(runs)} members, {args.replicas} registered",
              file=sys.stderr)
        return 1
    results = {}
    tables = {}
    for run in runs:
        table = run / "analysis" / "pl_interactions" / "pl_interactions.dat"
        if not table.is_file():
            print(f"{run}: no pl_interactions.dat", file=sys.stderr)
            return 1
        tables[run] = rows_of(table)
    results = {}
    for spec in args.pair:
        kind, residue, protein_atom, ligand_atom = spec.split(":")
        for run in runs:
            refused = not_measured(run)
            if any(str(k).startswith(kind) or kind.startswith(str(k)) for k in refused):
                print(f"{run}: its analysis did not measure {kind}: {refused}", file=sys.stderr)
                return 1
        totals = defaultdict(float)
        for run in runs:
            for row in tables[run]:
                if matches(row, kind, residue, protein_atom, ligand_atom):
                    totals[(row["kind"], row["protein_atom_name"], row["ligand_atom_name"])] += \
                        float(row["occupancy"]) / len(runs)
        if not totals:
            print(f"{spec}: no run has a matching row; check the kind and atom names",
                  file=sys.stderr)
            return 1
        chosen = max(totals, key=totals.get)
        if len(totals) > 1 and "*" not in (protein_atom, ligand_atom):
            print(f"{spec}: {len(totals)} pairs match; name the kind exactly", file=sys.stderr)
            return 1
        means, errors, per_run = [], [], []
        for run in runs:
            row = next((r for r in tables[run]
                        if (r["kind"], r["protein_atom_name"], r["ligand_atom_name"]) == chosen
                        and r["residue"] == residue), None)
            occupancy = float(row["occupancy"]) if row else 0.0
            error = (float(row["standard_error"]) if row and row.get("standard_error")
                     not in (None, "", "nan") else None)
            means.append(occupancy)
            errors.append(error)
            per_run.append({"run": str(run), "occupancy": occupancy,
                            "standard_error": error, "row_found": row is not None})
        result = compare(means, errors)
        result["verdict"] = verdict(result)
        result["pair"] = {"kind": chosen[0], "residue": residue,
                          "protein_atom": chosen[1], "ligand_atom": chosen[2]}
        result["other_matching_pairs"] = {":".join(k): v for k, v in totals.items() if k != chosen}
        result["runs"] = per_run
        results[spec] = result
        r = result
        print(f"{spec} -> {':'.join(chosen)}: R={r['means']} mean={r['mean_of_means']:.4f} "
              f"spread={r['observed_spread']} predicted={r['predicted_error']} "
              f"ratio={r['ratio']} {r['ratio_interval']} "
              f"variance_ratio={r['variance_ratio']} {r['variance_ratio_interval']} "
              f"-> {r['verdict']}")
    series = {}
    if args.series:
        document = json.loads(args.series.read_text())
        for name in args.analysis or ["rmsd", "rg"]:
            row = (document.get("analyses", {}).get(name) or {}).get(args.way)
            if row is None:
                print(f"{args.series}: no {args.way} comparison for {name}", file=sys.stderr)
                return 1
            row = dict(row, verdict=verdict(row))
            series[name] = row
            print(f"{name} ({args.way}): R={row.get('means')} ratio={row['ratio']} "
                  f"{row['ratio_interval']} variance_ratio={row['variance_ratio']} "
                  f"{row['variance_ratio_interval']} -> {row['verdict']}")
    args.out.write_text(json.dumps({"campaign": str(args.campaign), "way": args.way,
                                    "series": series, "pairs": results}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
