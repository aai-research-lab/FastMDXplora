#!/usr/bin/env python3
"""C2r: the registered predictions and the episode claim, by preparation.

    python c2r_test.py a9_episodes/episode_sensitivity.csv --out c2r.json

The CSV is episode_sensitivity.py's, over the twelve runs, with each run
labelled charged= or neutral=. It names each run's arm and preparation, so it
is the one list of runs this reads. For each run this takes:

  P1  Asp189 hydrogen-bond occupancy         (the CSV, default setting)
  P2  Asp189 mean dwell time of the bond     (the CSV, default setting)
  P3  ligand heavy-atom RMSD from the deposited pose, after a fit on the
      protein C-alpha atoms, symmetry-equivalent atoms matched (computed here,
      against the preparation's solvated.pdb, which holds the deposited pose)
  P4  protein-ligand hydrogen bonds per frame (analysis/pl_hbonds/pl_hbonds.dat,
      the Wernet-Nilsson criterion of pl_hbonds)
  P5  Gly219 mean dwell time of the bond     (the CSV, default setting)

The design is checked first: twelve runs, three preparations per arm, two
runs each, and every run's recount reproducing its own table. A preparation's
value is the mean over its runs. A prediction is supported when every charged
value lies beyond every neutral one in its direction; a tie is overlap.

The dwell time is frames with the bond x the saving interval / episodes. The
episode claim is judged for Asp189 and Gly219 at each of the 36 registered
settings: a setting separates when all three charged preparations' dwell times
lie above all three neutral ones. A charged preparation with no episode fails
the setting; a setting where a neutral preparation never forms the bond has no
neutral dwell time, is listed, and is left out. The claim stands for a residue
when every setting left in separates and at least one is left.

Also written: episode counts, the dwell time a bond with no memory would have
at the same occupancy (interval / (1 - occupancy)) and the ratio to it, the
difference of arm means over preparations with its standard error, and, per
run, how many of the Ca2+ site's four crystallographic oxygens lie within
0.30 nm in every frame.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from itertools import product
from pathlib import Path

import numpy as np

DIRECTION = {"P1": +1, "P2": +1, "P3": -1, "P4": +1, "P5": +1}
WHAT = {"P1": "ASP189 hydrogen-bond occupancy", "P2": "ASP189 mean dwell time (ps)",
        "P3": "ligand RMSD from the deposited pose (nm)",
        "P4": "hydrogen bonds per frame", "P5": "GLY219 mean dwell time (ps)"}
EPISODE_RESIDUES = ("ASP189", "GLY219")


REGISTERED_SETTINGS = set(product((-0.05, 0.0, 0.05), (1, 2, 5, 10), (0, 1, 2)))
CA_SITE = (("GLU70", "OE1"), ("ASN72", "O"), ("VAL75", "O"), ("GLU80", "OE2"))


def duration(row: dict) -> float:
    if not row.get("interval_ps"):
        raise SystemExit(f"{row['run']}: no saving interval in the CSV; dwell times need it")
    episodes = int(row["episodes"])
    if episodes == 0:
        return math.nan
    return int(row["frames_present"]) * float(row["interval_ps"]) / episodes


def memoryless(row: dict) -> float:
    """The dwell time a bond present in independent frames would have."""
    p = float(row["occupancy"])
    return math.inf if p >= 1.0 else float(row["interval_ps"]) / (1.0 - p)


def clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def separated(charged: list[float], neutral: list[float], sign: int) -> bool:
    if any(not math.isfinite(v) for v in charged + neutral):
        return False
    return (min(charged) > max(neutral)) if sign > 0 else (max(charged) < min(neutral))


def difference(preps: dict) -> dict:
    """Charged minus neutral over preparation means, with its standard error
    from the preparations' spread (Welch)."""
    c = np.array(list(preps["charged"].values()), float)
    n = np.array(list(preps["neutral"].values()), float)
    if not (np.all(np.isfinite(c)) and np.all(np.isfinite(n))):
        return {"difference": None, "standard_error": None}
    se = math.sqrt(c.var(ddof=1) / c.size + n.var(ddof=1) / n.size)
    return {"difference": float(c.mean() - n.mean()), "standard_error": se}


def by_preparation(values: dict[str, float], prep_of: dict[str, tuple[str, str]]):
    groups: dict[str, dict[str, list[float]]] = {"charged": defaultdict(list),
                                                 "neutral": defaultdict(list)}
    for run, value in values.items():
        arm, prep = prep_of[run]
        groups[arm][prep].append(value)
    return {arm: {p: float(np.mean(v)) for p, v in preps.items()}
            for arm, preps in groups.items()}


def heavy(atoms) -> list:
    return [a for a in atoms if a.element is not None and a.element.symbol != "H"]


def automorphisms(elements: list[str], xyz: np.ndarray) -> list[list[int]]:
    """Every relabelling of the ligand's heavy atoms that keeps elements and
    bonds, bonds taken from the reference geometry (< 0.19 nm)."""
    n = len(elements)
    d = np.linalg.norm(xyz[:, None] - xyz[None], axis=-1)
    bonded = (d < 0.19) & ~np.eye(n, dtype=bool)
    found: list[list[int]] = []

    def extend(mapping: list[int]):
        i = len(mapping)
        if i == n:
            found.append(list(mapping))
            return
        for j in range(n):
            if j in mapping or elements[j] != elements[i] or bonded[j].sum() != bonded[i].sum():
                continue
            if all(bonded[i, k] == bonded[j, mapping[k]] for k in range(i)):
                mapping.append(j)
                extend(mapping)
                mapping.pop()
    extend([])
    return found


def ligand_rmsd_from_deposited(run: Path, resname: str):
    import mdtraj as md

    from fastmdxplora.analysis.loading import load_trajectory
    from fastmdxplora.simulation.pipeline import setup_records_of
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from episode_sensitivity import trajectory_of

    records = setup_records_of(run)
    if records is None:
        raise SystemExit(f"{run}: its prepared system cannot be found")
    reference = next((Path(records) / name for name in ("solvated.pdb", "prepared.pdb")
                      if (Path(records) / name).is_file()), None)
    if reference is None:
        raise SystemExit(f"{run}: no solvated.pdb or prepared.pdb in {records}")
    ref = md.load(str(reference))
    traj_path, top_path = trajectory_of(run)
    traj = load_trajectory(str(traj_path), str(top_path))

    def key(atom):
        return (atom.residue.resSeq, atom.residue.name, atom.name)

    ref_index = {key(a): a.index for a in ref.topology.atoms}
    ca = [(a.index, ref_index[key(a)]) for a in traj.topology.atoms
          if a.name == "CA" and a.residue.is_protein and key(a) in ref_index]
    lig = [(a.index, ref_index[key(a)]) for a in heavy(traj.topology.atoms)
           if a.residue.name == resname and key(a) in ref_index]
    if len(ca) < 3 or not lig:
        raise SystemExit(f"{run}: matched {len(ca)} C-alpha and {len(lig)} ligand atoms")
    t_ca, r_ca = map(list, zip(*ca))
    t_lig, r_lig = map(list, zip(*lig))
    # Fit every frame on C-alpha onto the reference, then move the ligand with it.
    traj = traj.superpose(ref, atom_indices=t_ca, ref_atom_indices=r_ca)
    moved = traj.xyz[:, t_lig, :]
    target = ref.xyz[0, r_lig, :]
    elements = [traj.topology.atom(i).element.symbol for i in t_lig]
    best = None
    for perm in automorphisms(elements, target):
        rmsd = np.sqrt(((moved - target[perm]) ** 2).sum(-1).mean(-1))
        best = rmsd if best is None else np.minimum(best, rmsd)

    ion = [a.index for a in traj.topology.atoms
           if a.residue.name == "CA" and a.name == "CA" and not a.residue.is_protein]
    site = []
    for residue, name in CA_SITE:
        found = [a.index for a in traj.topology.atoms
                 if f"{a.residue.name}{a.residue.resSeq}" == residue and a.name == name]
        site.extend(found[:1])
    held = None
    if len(ion) == 1 and len(site) == 4:
        d = md.compute_distances(traj, [(ion[0], o) for o in site])
        held = {"site_oxygens_found": 4,
                "least_within_0.30_nm_in_any_frame": int((d < 0.30).sum(1).min()),
                "frames_with_at_least_3": float(((d < 0.30).sum(1) >= 3).mean())}
    return float(best.mean()), held


def hbonds_per_frame(run: Path) -> float:
    with (run / "analysis" / "pl_hbonds" / "pl_hbonds.dat").open() as handle:
        return float(np.mean([float(r["n_hbonds"]) for r in csv.DictReader(handle)]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--summary", type=Path,
                        help="episode_sensitivity.txt (default: beside the CSV)")
    parser.add_argument("--ligand", default="BEN")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    with args.csv.open() as handle:
        rows = list(csv.DictReader(handle))
    summary = (args.summary or args.csv.with_name("episode_sensitivity.txt")).read_text()
    prep_of = {r["run"]: (r["arm"], r["prepared_path"]) for r in rows}

    # The design: 3 preparations x 2 runs per arm, each run reproducing its table.
    problems = []
    for arm in ("charged", "neutral"):
        preps = defaultdict(list)
        for run, (a, prep) in prep_of.items():
            if a == arm:
                preps[prep].append(run)
        if "" in preps:
            problems.append(f"{arm}: {len(preps[''])} runs with no recorded preparation")
        if len(preps) != 3 or any(len(v) != 2 for v in preps.values()):
            problems.append(f"{arm}: {len(preps)} preparations with "
                            f"{sorted(len(v) for v in preps.values())} runs; 3 x 2 registered")
    if set(a for a, _ in prep_of.values()) != {"charged", "neutral"}:
        problems.append("runs must be labelled charged= and neutral=")
    reproduced = sum(1 for run in prep_of
                     if any(run in line and "reproduces the run's own table" in line
                            for line in summary.splitlines()))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1

    def at(row):
        return (round(float(row["cutoff_offset_nm"]), 4), int(row["stride"]),
                int(row["breaks_joined"]))

    per_run: dict[str, dict[str, float]] = {k: {} for k in DIRECTION}
    counts: dict[str, dict[str, int]] = {r: {} for r in EPISODE_RESIDUES}
    reference: dict[str, dict[str, float]] = {r: {} for r in EPISODE_RESIDUES}
    setting_rows: dict[tuple, dict[str, dict[str, dict]]] = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        if r["interaction"] != "hydrogen_bond" or r["residue"] not in EPISODE_RESIDUES:
            continue
        setting_rows[at(r)][r["residue"]][r["run"]] = r
        if at(r) == (0.0, 1, 0):
            counts[r["residue"]][r["run"]] = int(r["episodes"])
            d, m = duration(r), memoryless(r)
            reference[r["residue"]][r["run"]] = d / m if math.isfinite(d) and m > 0 else math.nan
            if r["residue"] == "ASP189":
                per_run["P1"][r["run"]] = float(r["occupancy"])
                per_run["P2"][r["run"]] = d
            else:
                per_run["P5"][r["run"]] = d
    calcium = {}
    for run in prep_of:
        per_run["P3"][run], calcium[run] = ligand_rmsd_from_deposited(Path(run), args.ligand)
        per_run["P4"][run] = hbonds_per_frame(Path(run))

    predictions = {}
    for name, sign in DIRECTION.items():
        preps = by_preparation(per_run[name], prep_of)
        charged, neutral = list(preps["charged"].values()), list(preps["neutral"].values())
        predictions[name] = {"what": WHAT[name], "charged": preps["charged"],
                             "neutral": preps["neutral"],
                             "supported": separated(charged, neutral, sign),
                             **difference(preps), "per_run": per_run[name]}

    settings = set(setting_rows)
    grid_ok = settings == {(round(a, 4), b, c) for a, b, c in REGISTERED_SETTINGS}
    claim = {}
    for residue in EPISODE_RESIDUES:
        failed, left_out, ratios = [], [], []
        for setting in sorted(settings):
            dwell = {run: duration(row) for run, row in setting_rows[setting][residue].items()}
            preps = by_preparation(dwell, prep_of)
            charged, neutral = list(preps["charged"].values()), list(preps["neutral"].values())
            if any(not math.isfinite(v) for v in neutral):
                left_out.append(setting)
                continue
            if all(math.isfinite(v) for v in charged) and max(neutral) > 0:
                ratios.append(min(charged) / max(neutral))
            if not separated(charged, neutral, +1):
                failed.append(setting)
        if reproduced != len(prep_of):
            status = (f"not made: {reproduced} of {len(prep_of)} runs reproduced "
                      "their own table at the default setting")
        elif not grid_ok:
            status = "not made: the CSV's settings are not the 36 registered"
        elif len(left_out) == len(settings):
            status = "not made: no setting has a neutral dwell time in every preparation"
        else:
            status = "stands" if not failed else "withdrawn"
        claim[residue] = {"status": status, "settings": len(settings),
                          "failed_settings": failed, "left_out_settings": left_out,
                          "smallest_ratio": min(ratios) if ratios else None,
                          "episodes_default": counts[residue],
                          "dwell_over_memoryless_default": reference[residue]}

    for name, p in predictions.items():
        print(f"{name} {p['what']}: charged {sorted(round(v, 4) for v in p['charged'].values())}"
              f" neutral {sorted(round(v, 4) for v in p['neutral'].values())}"
              f" -> {'supported' if p['supported'] else 'not supported'}")
    for residue, c in claim.items():
        print(f"episode claim {residue}: {c['status']}")
    args.out.write_text(json.dumps(clean({"predictions": predictions, "episode_claim": claim,
                                          "runs_reproducing_own_table": reproduced,
                                          "calcium_site": calcium}), indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
