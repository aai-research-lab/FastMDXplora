#!/usr/bin/env python3
"""V3 arm 2: basin free energies of alanine dipeptide from the metadynamics
surface and from the unbiased reference runs, and the registered verdict.

    python v3_basins.py METAD_RUN REF_RUN [REF_RUN ...] --out v3_basins.json

METAD_RUN holds simulation/metadynamics_surface.json (or it beside the run);
each REF_RUN holds analysis/dihedrals/dihedrals.dat. The surface's first axis
must be phi; --axes psi,phi says otherwise.

Basins are the regions of V3-2-alanine-dipeptide.md. For a region X,
dG_X = -kT ln(P_X / P_PPII): in a reference run P_X is the fraction of frames
in X; on the surface it is the sum of exp(-F/kT) over grid points in X, with
the repeated point at +180 degrees dropped on each periodic axis.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

R_KJ = 0.0083144626  # kJ/mol/K
#: The table of V3-2-alanine-dipeptide.md, in degrees, phi on [-180, 180) and
#: psi on (-180, 180]. Each entry: phi interval, its closed ends, and the psi
#: set, "extended" (psi > 50 or psi <= -120), "alpha" (-120 < psi <= 50) or
#: "left" (-90 < psi <= 120).
REGIONS = {
    "PPII": ((-110.0, 0.0), (False, False), "extended"),
    "beta": ((-180.0, -110.0), (True, True), "extended"),
    "alpha-R": ((-180.0, 0.0), (True, False), "alpha"),
    "alpha-L/C7ax": ((0.0, 180.0), (True, False), "left"),
}
PSI_SETS = {"extended": ((50.0, 240.0),), "alpha": ((-120.0, 50.0),),
            "left": ((-90.0, 120.0),)}
COMPARED = ("alpha-R", "beta", "alpha-L/C7ax")
CORE_DEG = 10.0
MIN_ENTRIES = 10
MAX_TWO_SE = 2.5
FLOOR_KJ = 1.0


def wrap_phi(x):
    """phi on [-180, 180)."""
    return np.mod(np.asarray(x, float) + 180.0, 360.0) - 180.0


def wrap_psi(x):
    """psi on (-180, 180]."""
    return 180.0 - np.mod(180.0 - np.asarray(x, float), 360.0)


def in_region(phi, psi, name, shrink=0.0):
    """The table's inequalities, literally; a core is the region with every
    boundary moved inward by `shrink` degrees."""
    (lo, hi), (closed_lo, closed_hi), psi_set = REGIONS[name]
    phi, psi = wrap_phi(phi), wrap_psi(psi)
    lo, hi = lo + shrink, hi - shrink
    ok_phi = ((phi >= lo) if closed_lo and not shrink else (phi > lo)) & \
             ((phi <= hi) if closed_hi and not shrink else (phi < hi))
    a, b = PSI_SETS[psi_set][0]
    a, b = a + shrink, b - shrink
    # psi in (a, b], measured upward from a, so the extended set wraps.
    d = np.mod(psi - a, 360.0)
    ok_psi = (d > 0.0) & (d <= b - a)
    return ok_phi & ok_psi


def entries(phi: np.ndarray, psi: np.ndarray) -> dict[str, int]:
    """Entries into each basin's core from another basin's core."""
    core = np.full(phi.size, -1)
    names = list(REGIONS)
    for k, name in enumerate(names):
        core[in_region(phi, psi, name, CORE_DEG)] = k
    out = {name: 0 for name in names}
    last = -1
    for k in core:
        if k < 0:
            continue
        if last >= 0 and k != last:
            out[names[k]] += 1
        last = k
    return out


def free_energies(weight_of) -> dict[str, float]:
    p = {name: weight_of(name) for name in REGIONS}
    if p["PPII"] <= 0:
        return {name: math.nan for name in COMPARED}
    return {name: (-math.log(p[name] / p["PPII"]) if p[name] > 0 else math.inf)
            for name in COMPARED}


def reference_run(run: Path, kt: float) -> dict:
    table = run / "analysis" / "dihedrals" / "dihedrals.dat"
    with table.open() as handle:
        rows = [r for r in csv.DictReader(handle)
                if r.get("phi_deg") not in (None, "", "nan")
                and r.get("psi_deg") not in (None, "", "nan")]
    phi = np.array([float(r["phi_deg"]) for r in rows])
    psi = np.array([float(r["psi_deg"]) for r in rows])
    frames = len({r["frame"] for r in rows})
    if frames != phi.size:
        raise SystemExit(f"{table}: {phi.size} phi/psi pairs over {frames} frames; "
                         "expected one residue with both angles")
    assigned = np.zeros(phi.size, bool)
    for name in REGIONS:
        assigned |= in_region(phi, psi, name)
    dg = free_energies(lambda name: float(in_region(phi, psi, name).mean()))
    return {"run": str(run), "frames": int(phi.size),
            "dG_kjmol": {k: kt * v for k, v in dg.items()},
            "entries": entries(phi, psi),
            "unassigned_fraction": float(1 - assigned.mean()),
            "phi_above_150_fraction": float((phi > 150).mean())}


def surface_of(run: Path) -> dict:
    for path in (run / "simulation" / "metadynamics_surface.json",
                 run / "metadynamics_surface.json"):
        if path.is_file():
            return json.loads(path.read_text())
    raise SystemExit(f"{run}: no metadynamics_surface.json")


def metad(run: Path, axes_order: str, temperature: float | None):
    record = surface_of(run)
    if record.get("dimensions") != 2 or record.get("free_energy_kjmol") is None:
        raise SystemExit(f"{run}: no two-dimensional surface")
    t = temperature or (record.get("evidence") or {}).get("temperature_K")
    if not t:
        raise SystemExit("no temperature recorded; give --temperature")
    kt = R_KJ * float(t)
    f = np.asarray(record["free_energy_kjmol"], float)
    a0, a1 = (np.degrees(np.asarray(a, float)) for a in record["axes"])
    # Drop the repeated end point of a full turn.
    if np.isclose(a0[-1] - a0[0], 360.0):
        a0, f = a0[:-1], f[:-1, :]
    if np.isclose(a1[-1] - a1[0], 360.0):
        a1, f = a1[:-1], f[:, :-1]
    g0, g1 = np.meshgrid(a0, a1, indexing="ij")
    phi, psi = (g0, g1) if axes_order == "phi,psi" else (g1, g0)
    w = np.exp(-(f - f.min()) / kt)
    dg = free_energies(lambda name: float(w[in_region(phi, psi, name)].sum()))
    return kt, float(t), {k: kt * v for k, v in dg.items()}, record


def axis_order(run: Path) -> str:
    """phi,psi or psi,phi, from the TORSION lines of the run's PLUMED input,
    in the order the surface's axes follow. phi is the torsion through
    C(ACE)-N-CA-C, psi the one through N-CA-C-N(NME): told apart by which
    shares its first atom with the other's second."""
    import re
    for path in (run / "simulation" / "plumed.dat", run / "plumed.dat"):
        if path.is_file():
            torsions = [tuple(int(a) for a in m.group(1).split(","))
                        for m in re.finditer(r"TORSION[^\n]*ATOMS=([0-9,]+)", path.read_text())]
            break
    else:
        raise SystemExit(f"{run}: no plumed.dat; give --axes")
    if len(torsions) != 2 or any(len(t) != 4 for t in torsions):
        raise SystemExit(f"{run}: plumed.dat holds {len(torsions)} torsions; give --axes")
    first, second = torsions
    # phi = (C, N, CA, C') and psi = (N, CA, C', N'): psi's first three atoms
    # are phi's last three.
    if first[1:] == second[:3]:
        return "phi,psi"
    if second[1:] == first[:3]:
        return "psi,phi"
    raise SystemExit(f"{run}: the two torsions {torsions} are not phi and psi of one residue")


def clean(value):
    """JSON without Infinity or NaN."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("metad", type=Path)
    parser.add_argument("reference", type=Path, nargs="+")
    parser.add_argument("--axes", choices=["phi,psi", "psi,phi"],
                        help="which torsion each surface axis is; read from the run's "
                             "plumed.dat unless given")
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    axes = args.axes or axis_order(args.metad)
    kt, t, dg_metad, record = metad(args.metad, axes, args.temperature)
    refs = [reference_run(run, kt) for run in args.reference]
    n = len(refs)
    basins = {}
    for name in COMPARED:
        values = np.array([r["dG_kjmol"][name] for r in refs])
        least = min(r["entries"][name] for r in refs)
        finite = np.all(np.isfinite(values))
        mean = float(values.mean()) if finite else math.inf
        se = float(values.std(ddof=1) / math.sqrt(n)) if finite and n > 1 else math.inf
        determined = finite and least >= MIN_ENTRIES and 2 * se <= MAX_TWO_SE
        tolerance = max(FLOOR_KJ, 2 * se) if determined else None
        difference = dg_metad[name] - mean if finite else None
        basins[name] = {
            "dG_metad_kjmol": dg_metad[name], "dG_ref_kjmol": mean if finite else None,
            "se_ref_kjmol": se if finite else None, "fewest_entries": int(least),
            "determined": bool(determined), "difference_kjmol": difference,
            "tolerance_kjmol": tolerance,
            "verdict": ("not determined" if not determined else
                        "pass" if abs(difference) <= tolerance else "fail"),
        }
    judged = [b["verdict"] for b in basins.values() if b["verdict"] != "not determined"]
    arm = ("no basin determined" if not judged else
           "pass" if all(v == "pass" for v in judged) else "fail")
    result = {"temperature_K": t, "reference_runs": n, "basins": basins,
              "arm": arm, "surface_refused": record.get("refused"),
              "surface_accepted": record.get("refused") is None,
              "surface_gates": {k: (record.get("evidence") or {}).get(k)
                                for k in ("per_dimension", "convergence", "hills",
                                          "bias_factor", "first_hill_height_kjmol",
                                          "last_hill_height_kjmol")},
              "axes": axes,
              "references": refs}
    for name, b in basins.items():
        print(f"{name:13s} metad {b['dG_metad_kjmol']:7.2f}  ref {b['dG_ref_kjmol']}"
              f" +- {b['se_ref_kjmol']}  entries>={b['fewest_entries']}  -> {b['verdict']}")
    print(f"arm: {arm}; surface accepted: {result['surface_accepted']}")
    args.out.write_text(json.dumps(clean(result), indent=2, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
