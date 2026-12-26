#!/usr/bin/env python3
"""How much the episode counts depend on the cutoff, the saving interval and
brief breaks: the sensitivity the case study states and had not computed.

An episode is a maximal run of consecutive analysed frames in which a
residue is in contact with the ligand (any of its atom pairs, as the
`pl_interactions_by_residue.dat` table counts it). This counts them again
for each run named, with FastMDXplora's own interaction analysis
(`analysis.pl_interactions` and `analysis.interaction_summary`, the rules of
`analysis.interactions`), at:

  * each rule's default distance cutoff and at it plus and minus 0.05 nm
    (hydrogen bond donor-acceptor, salt bridge, hydrophobic);
  * strides 1, 2, 5 and 10 over the saved frames;
  * breaks not joined, and breaks of one and of two frames (at that stride)
    joined, so a contact absent for a frame or two between two presences
    counts as one episode.

    python episode_sensitivity.py [ARM=]RUN_OR_STUDY [...] --out DIR

Each argument is a run, or a study whose runs are found by manifest.json
underneath; `charged=runs/c2r-charged` labels its runs with an arm, which
the summary compares, both over the runs pooled and over the means of each
prepared system (C2r's unit is the preparation). Reads only: nothing is
written into the runs. Writes DIR/episode_sensitivity.csv (one row per run,
residue, interaction, cutoff, stride and join) and DIR/episode_sensitivity.txt
(a plain text summary).

At the default cutoff, stride 1 and no join, each count is checked against
the run's own pl_interactions_by_residue.dat: the line "reproduces the run's
own table" says the recount is the run's analysis; a kind the table has no
row for at all, where the run's options.json `not_measured` says its analysis
did not count it, is "not in the run's table", recounted but not compared.
Where a run DIFFERS, a run has no table and is "not compared" (allowed only
with --allow-uncompared), or an argument finds no run, no CSV is written:
the summary goes to DIR/episode_sensitivity_FAILED.txt, saying why, and the
exit is 1. So does a run that was skipped (no ligand residue name) or could not
be recounted (an error, named). Whatever an earlier run left in DIR (CSV,
summary, FAILED file) is renamed *_stale before anything is recounted, so a
crash cannot leave it under its own name; a success removes the *_stale
files.

It is meant for runs analysed by the release it runs on (2.6.1 for the
reruns): 2.6.x's hydrogen-bond rule is not 2.5.7's, so a 2.5.7 table DIFFERS
(at Ser190 first).
"""

from __future__ import annotations

import argparse
import csv
import inspect
import json
import platform
import sys
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

#: The rules whose distance cutoff is varied: interaction kind (as the
#: analysis's `kinds` option names it) and the rule's function.
RULES = {"hydrogen_bond": "hydrogen_bonds", "salt_bridge": "salt_bridges",
         "hydrophobic": "hydrophobic_contacts"}
RESIDUES = ("ASP189", "SER190", "GLY219", "VAL213")
STRIDES = (1, 2, 5, 10)
JOINS = (0, 1, 2)
DELTA_NM = 0.05
#: Said of a run whose recount could not be set beside its own table.
NOT_COMPARED = "not compared"
#: Said of a run that was not recounted, and why: each is a failure.
SKIPPED = "skipped"
NOT_RECOUNTED = "could not be recounted"
#: Said of a kind the run's own table has no row for at all.
NOT_IN_TABLE = "not in the run's table"
#: Constructor options of ProteinLigandInteractions a run may have set.
PASSED_ON = ("ligand_resname", "protein_selection", "ligand_chemistry",
             "ligand_net_charge", "periodic")


def family(kind: str) -> str:
    """The interaction as the analysis's `kinds` option names it: a hydrogen
    bond's direction (`hydrogen_bond_ligand_donor`, `..._protein_donor`,
    since 2.6.0) is joined into one, as the preprint's tables counted it."""
    return "hydrogen_bond" if kind.startswith("hydrogen_bond") else kind


# ----------------------------------------------------------------------------
# Episodes
# ----------------------------------------------------------------------------
def join_breaks(present: np.ndarray, frames: int) -> np.ndarray:
    """`present` with every absence of at most `frames` frames between two
    presences filled in. Absences before the first presence or after the
    last are not breaks and stay as they are."""
    out = np.asarray(present, bool).copy()
    if frames <= 0 or not out.any():
        return out
    edges = np.diff(out.astype(np.int8), prepend=1, append=1)
    starts = np.flatnonzero(edges == -1)      # first absent frame of a gap
    ends = np.flatnonzero(edges == 1)          # first present frame after it
    for a, b in zip(starts, ends):
        if 0 < a and b < out.size and b - a <= frames:
            out[a:b] = True
    return out


def episodes(present: np.ndarray) -> int:
    """FastMDXplora's count: how many times it appeared after being absent."""
    from fastmdxplora.analysis.interaction_summary import _episodes
    return int(_episodes(np.asarray(present, bool)))


# ----------------------------------------------------------------------------
# One run
# ----------------------------------------------------------------------------
def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def trajectory_of(run: Path) -> tuple[Path, Path]:
    """The trajectory and topology the run's analysis read (as
    `analysis.analyze.run` finds them)."""
    traj = top = None
    try:
        from fastmdxplora.analysis.analyze import study_trajectory
        traj, top = study_trajectory(run)
    except Exception:  # noqa: BLE001 - an older release, or no join
        pass
    traj = traj or run / "simulation" / "production.dcd"
    if top is None:
        saved = run / "simulation" / "trajectory_topology.pdb"
        top = saved if saved.is_file() else run / "simulation" / "topology.pdb"
    return Path(traj), Path(top)


def analysis_options(run: Path) -> dict:
    """The options the run's pl_interactions was given that change what it
    finds: from its options.json, then the study's resolved config."""
    found = {}
    record = load_json(run / "analysis" / "pl_interactions" / "options.json") or {}
    found.update({k: v for k, v in (record.get("options") or {}).items()
                  if k in PASSED_ON and v is not None})
    try:
        import yaml
        cfg = yaml.safe_load((run / "resolved_config.yml").read_text(encoding="utf-8")) or {}
        given = ((cfg.get("analysis") or {}).get("options") or {}).get("pl_interactions") or {}
        found.update({k: v for k, v in given.items() if k in PASSED_ON and v is not None})
    except Exception:  # noqa: BLE001 - no config, or no PyYAML
        pass
    if not found.get("ligand_resname"):
        try:
            from fastmdxplora.analysis.analyze import _detect_ligand_resname
            found["ligand_resname"] = _detect_ligand_resname(run)
        except Exception:  # noqa: BLE001
            pass
    return found


def chemistry_folder(run: Path) -> Path | None:
    """Where the analysis looked for the ligand's chemistry: the first folder
    from the run up holding setup/ligands, else the setup records of the
    system the run simulated (`ProteinLigandInteractions._run_directory`,
    `._setup_it_simulated`)."""
    for candidate in (run, *run.parents):
        if (candidate / "setup" / "ligands").is_dir():
            return candidate
    try:
        from fastmdxplora.simulation.pipeline import setup_records_of
    except ImportError:
        return None
    for candidate in (run, *run.parents):
        records = setup_records_of(candidate)
        if records is not None and (records / "ligands").is_dir():
            return records
    return None


def default_cutoffs() -> dict[str, float]:
    """Each varied rule's default distance cutoff, from its signature."""
    from fastmdxplora.analysis import interactions as rules
    return {kind: float(inspect.signature(getattr(rules, name))
                        .parameters["distance_nm"].default)
            for kind, name in RULES.items()}


@contextmanager
def rules_at(offset_nm: float, caught: list):
    """FastMDXplora's rules with each varied cutoff moved by `offset_nm`, the
    contacts they find collected in `caught`, and nothing deposited into a run
    (`deposit_perceived_chemistry` writes a perceived ligand's SDF there)."""
    from fastmdxplora.analysis import interactions as rules
    from fastmdxplora.analysis import ligand_chemistry
    saved = {name: getattr(rules, name) for name in RULES.values()}
    deposit = ligand_chemistry.deposit_perceived_chemistry
    defaults = default_cutoffs()

    def wrapped(kind, original):
        def call(*args, **kwargs):
            kwargs["distance_nm"] = defaults[kind] + offset_nm
            found = original(*args, **kwargs)
            caught.extend(found)
            return found
        return call

    try:
        for kind, name in RULES.items():
            setattr(rules, name, wrapped(kind, saved[name]))
        ligand_chemistry.deposit_perceived_chemistry = lambda *a, **k: None
        yield
    finally:
        for name, original in saved.items():
            setattr(rules, name, original)
        ligand_chemistry.deposit_perceived_chemistry = deposit


def own_table(run: Path) -> dict[tuple[str, str], tuple[int, int]]:
    """The run's own residue table: (residue, kind) -> (frames, episodes)."""
    path = run / "analysis" / "pl_interactions" / "pl_interactions_by_residue.dat"
    out = {}
    try:
        with path.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                out[(r["residue"], r["kind"])] = (int(r["frames_present"]), int(r["episodes"]))
    except (OSError, KeyError, ValueError):
        return {}
    return out


def compare_with_own(run: Path, residues, kinds, n, caught, residue_of, masks) -> str:
    """The recount at the defaults, stride 1 and no join, set beside the run's
    own residue table. A row is compared by its exact kind where the
    installed version names it so, and by its family where the table joins a
    hydrogen bond's two directions into one, as releases before 2.6.0 did.

    A kind the run's table has no row for at all is said "not in the run's
    table", rather than DIFFERS, only where the run's options.json
    `not_measured` names it: the run's analysis did not count it (a 2.5.7
    table has no salt bridge where the ligand's charge was undetermined, and
    says so there), so there is nothing to compare it with. A kind the
    analysis counted and found nowhere, which the recount finds, DIFFERS."""
    from fastmdxplora.analysis import interaction_summary as summary
    table = own_table(run)
    if not table:
        return f"{run}: {NOT_COMPARED}: it has no pl_interactions_by_residue.dat"
    in_table = {family(k[1]) for k in table}
    record = load_json(run / "analysis" / "pl_interactions" / "options.json") or {}
    unmeasured = (record.get("findings") or {}).get("not_measured") or {}
    theirs = {k: v for k, v in table.items()
              if k[0] in residues and family(k[1]) in kinds}
    exact = {(r["residue"], r["kind"]): (r["frames_present"], r["episodes"])
             for r in summary.residue_occupancies(caught, n, residue_of)
             if r["residue"] in residues}
    joined = {k: (int(m.sum()), episodes(m)) for k, m in masks.items()}
    differ, absent = {}, {}
    for key, given in theirs.items():
        mine = exact.get(key, joined.get(key, (0, 0)))
        if mine != given:
            differ[key] = (mine, given)
    for key, mine in exact.items():
        if key in theirs or (key[0], family(key[1])) in theirs:
            continue
        if family(key[1]) in in_table or not any(
                family(k) == family(key[1]) for k in unmeasured):
            differ[key] = (mine, None)
        else:
            absent[key] = mine
    if differ:
        return (f"{run}: DIFFERS from the run's own table: "
                + "; ".join(f"{r} {k}: recount (frames, episodes) {a}, table {b}"
                            for (r, k), (a, b) in sorted(differ.items())))
    said = f"{run}: reproduces the run's own table ({len(theirs)} rows)"
    for kind in sorted({family(k) for _, k in absent}):
        why = unmeasured.get(kind) or next(
            (v for k, v in unmeasured.items() if family(k) == kind), None)
        found = ", ".join(f"{r} {k} (frames, episodes) {v}"
                          for (r, k), v in sorted(absent.items()) if family(k) == kind)
        said += (f"; {kind} {NOT_IN_TABLE}" + (f" (its analysis did not count it: {str(why)[:120]})" if why else "")
                 + f", recounted {found}")
    return said


def recount(run: Path, arm: str, residues, delta: float, strides, joins,
            kinds) -> tuple[list[dict], list[str]]:
    """Every row for one run, and what was said of it."""
    from fastmdxplora.analysis.loading import load_trajectory
    from fastmdxplora.analysis.pl_interactions import ProteinLigandInteractions
    from fastmdxplora.analysis.residues import named, several_chains

    notes = []
    traj_path, top_path = trajectory_of(run)
    options = analysis_options(run)
    if not options.get("ligand_resname"):
        return [], [f"{run}: {SKIPPED}: no ligand residue name recorded"]
    try:
        from fastmdxplora.analysis.analyze import _saving_interval_ps
        interval = _saving_interval_ps(run, trajectory=traj_path)
    except Exception:  # noqa: BLE001
        interval = None
    traj = load_trajectory(str(traj_path), str(top_path), saving_interval_ps=interval)
    n = int(traj.n_frames)
    qualified = several_chains(traj.topology)

    def residue_of(index: int) -> str:
        return named(traj.topology.atom(index).residue, qualified=qualified)

    chem = chemistry_folder(run)

    class ReadOnly(ProteinLigandInteractions):
        """The run's analysis, its ligand's chemistry read where the run's
        was, and nothing written."""
        def _run_directory(self):
            return chem

        def _setup_it_simulated(self):
            return None

    defaults = default_cutoffs()
    prepared = prepared_path = None
    try:
        from fastmdxplora.simulation.pipeline import setup_records_of
        records = setup_records_of(run)
        if records is not None:
            prepared_path = str(Path(records).resolve())
            prepared = (records.parent.name if records.name == "setup" else records.name)
    except Exception:  # noqa: BLE001
        pass

    rows, reproduced = [], []
    for offset in (-delta, 0.0, +delta):
        caught: list = []
        analysis = ReadOnly(kinds=list(kinds), **options)
        with rules_at(offset, caught):
            analysis.compute(traj)
        chemistry = (analysis.findings.get("ligand_chemistry") or {})
        if offset == 0.0:
            notes.append(f"{run}: {n} frames"
                         + (f" saved every {interval:g} ps" if interval else "")
                         + f"; ligand {options['ligand_resname']}, chemistry "
                         f"{chemistry.get('source', '?')} ({chemistry.get('detail', '')}, "
                         f"formal charge {chemistry.get('formal_charge', '?')})"
                         + (f"; prepared system {prepared}" if prepared else ""))
        masks: dict[tuple[str, str], np.ndarray] = {}
        for contact in caught:
            key = (residue_of(contact.protein_atom), family(contact.kind))
            if key[0] not in residues:
                continue
            if key not in masks:
                masks[key] = np.zeros(n, bool)
            masks[key][contact.frame] = True
        if offset == 0.0:
            reproduced.append(compare_with_own(run, residues, kinds, n, caught,
                                               residue_of, masks))
        for residue in residues:
            for kind in kinds:
                present = masks.get((residue, kind), np.zeros(n, bool))
                for stride in strides:
                    sub = present[::stride]
                    for join in joins:
                        filled = join_breaks(sub, join)
                        rows.append({
                            "arm": arm, "run": str(run), "prepared": prepared or "",
                            "prepared_path": prepared_path or "",
                            "residue": residue, "interaction": kind,
                            "cutoff_nm": round(defaults[kind] + offset, 4),
                            "cutoff_offset_nm": round(offset, 4),
                            "stride": stride,
                            "interval_ps": (round(interval * stride, 6) if interval else ""),
                            "breaks_joined": join,
                            "frames": int(sub.size),
                            "frames_present": int(filled.sum()),
                            "occupancy": round(float(filled.mean()) if sub.size else 0.0, 4),
                            "episodes": episodes(filled),
                        })
    return rows, notes + reproduced


# ----------------------------------------------------------------------------
# Summary
# ----------------------------------------------------------------------------
def _spread(values) -> str:
    return ", ".join(f"{v:.4g}" for v in values) or "-"


def _compare(values: dict) -> str:
    """Whether two arms' values overlap, and the ratio of their means."""
    lo, hi = sorted(values, key=lambda a: np.mean(values[a]))
    overlap = max(values[lo]) >= min(values[hi])
    ratio = (np.mean(values[hi]) / np.mean(values[lo])
             if np.mean(values[lo]) > 0 else float("inf"))
    return f"{'yes' if overlap else 'no':>3}  {ratio:>7.3g} ({hi}/{lo})"


def summarise(rows: list[dict], notes: list[str], header: list[str]) -> str:
    """Per residue and interaction, each variant: the arms' episodes run by
    run, and the mean of each preparation's runs. The two arms are compared
    both ways: over runs, which are not independent where they share a
    preparation, and over preparation means, which are."""
    out = list(header) + [""] + notes + [""]
    arms = sorted({r["arm"] for r in rows})
    out.append("Per variant: each arm's episodes by run, then the mean over each "
               "preparation's runs (a run without a recorded preparation is its own).")
    if len(arms) == 2:
        out.append("'runs' and 'preps' say whether the arms overlap, and the ratio of the "
                   "arm means, over runs and over preparation means. Preparations are "
                   "compared only where each arm has at least two: one mean against one "
                   "says nothing about their spread.")
    out.append("")
    by = defaultdict(list)
    for r in rows:
        by[(r["residue"], r["interaction"])].append(r)
    for (residue, kind), group in sorted(by.items()):
        if not any(r["frames_present"] for r in group):
            continue
        out.append(f"== {residue} {kind}")
        variants = sorted({(r["cutoff_nm"], r["stride"], r["breaks_joined"]) for r in group})
        for cutoff, stride, join in variants:
            runs, preps = {}, {}
            for a in arms:
                mine = [r for r in group if r["arm"] == a
                        and (r["cutoff_nm"], r["stride"], r["breaks_joined"]) == (cutoff, stride, join)]
                runs[a] = sorted(r["episodes"] for r in mine)
                pooled = defaultdict(list)
                for r in mine:
                    pooled[r.get("prepared_path") or r["prepared"] or r["run"]].append(
                        r["episodes"])
                preps[a] = sorted(float(np.mean(v)) for v in pooled.values())
            line = f"   cutoff {cutoff:.3f} nm  stride {stride:>2}  joined {join}:  " + "; ".join(
                f"{a} runs {_spread(runs[a])}, preps {_spread(preps[a])}" for a in arms)
            if len(arms) == 2 and all(runs[a] for a in arms):
                line += f"  | runs {_compare(runs)}  preps " + (
                    _compare(preps) if all(len(preps[a]) > 1 for a in arms)
                    else "not compared, fewer than two preparations in an arm")
            out.append(line)
        out.append("")
    return "\n".join(out) + "\n"


def runs_under(root: Path) -> list[Path]:
    if (root / "manifest.json").is_file():
        return [root]
    return sorted(m.parent for m in root.rglob("manifest.json")
                  if not any(p.startswith(".") for p in m.relative_to(root).parts)
                  and ((m.parent / "simulation" / "production.dcd").is_file()
                       or (m.parent / "joined" / "production.dcd").is_file()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", help="[ARM=]RUN_OR_STUDY")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--residues", nargs="+", default=list(RESIDUES))
    ap.add_argument("--kinds", nargs="+", default=list(RULES), choices=list(RULES))
    ap.add_argument("--strides", nargs="+", type=int, default=list(STRIDES))
    ap.add_argument("--delta", type=float, default=DELTA_NM,
                    help="nm either side of each default cutoff")
    ap.add_argument("--allow-uncompared", action="store_true",
                    help="write the table where a run has no table of its own to "
                         "compare the recount with")
    args = ap.parse_args(argv)

    import fastmdxplora
    header = [f"# episode_sensitivity  host={platform.node()}  "
              f"at={datetime.now(timezone.utc).isoformat(timespec='seconds')}",
              f"# fastmdxplora {getattr(fastmdxplora, '__version__', '?')} from "
              f"{Path(fastmdxplora.__file__).parent}",
              "# default cutoffs (nm): " + ", ".join(
                  f"{k} {v:g}" for k, v in default_cutoffs().items())
              + f"; varied by +-{args.delta:g} nm; strides "
              + ", ".join(map(str, args.strides)) + "; breaks of 0, 1, 2 frames joined",
              "# an episode is a maximal run of analysed frames in which the residue "
              "is in contact through any of its atom pairs"]
    # Whatever an earlier run left here is renamed before anything is
    # recounted, so that a failure, or a crash, cannot leave it to be read as
    # this run's; a success removes it.
    args.out.mkdir(parents=True, exist_ok=True)
    table = args.out / "episode_sensitivity.csv"
    summary_at = args.out / "episode_sensitivity.txt"
    failed_at = args.out / "episode_sensitivity_FAILED.txt"
    stale = []
    for old in (table, summary_at, failed_at):
        if old.exists():
            moved = old.with_name(old.stem + "_stale" + old.suffix)
            old.replace(moved)
            stale.append(moved.name)
    rows, notes, missing = [], [], []
    for given in args.runs:
        arm, _, path = given.rpartition("=")
        root = Path(path).expanduser()
        found = runs_under(root)
        if not found:
            missing.append(f"{root}: no run with a trajectory found")
        for run in found:
            print(f"recounting {run}", file=sys.stderr, flush=True)
            try:
                got, said = recount(run, arm or root.name, args.residues, args.delta,
                                    args.strides, JOINS, args.kinds)
            except Exception as exc:  # noqa: BLE001 - a failure, named
                got, said = [], [f"{run}: {NOT_RECOUNTED}: {type(exc).__name__}: {exc}"]
            rows.extend(got)
            notes.extend(said)
    differs = [n for n in notes if "DIFFERS" in n]
    uncompared = [n for n in notes if f": {NOT_COMPARED}:" in n]
    not_done = [n for n in notes if f": {SKIPPED}:" in n or f": {NOT_RECOUNTED}:" in n]
    failed = []
    if not_done:
        failed.append(f"{len(not_done)} run(s) were not recounted")
    if missing:
        failed.append(f"{len(missing)} argument(s) found no run: " + "; ".join(missing))
    if differs:
        failed.append(f"{len(differs)} run(s) DIFFER from their own table, so the recount "
                      "is not those runs' analysis")
    if uncompared and not args.allow_uncompared:
        failed.append(f"{len(uncompared)} run(s) {NOT_COMPARED} (no table of their own); "
                      "give --allow-uncompared to write the table anyway")
    if not rows and not failed:
        failed.append("nothing was recounted")
    if failed:
        text = summarise(rows, ["NOT WRITTEN: episode_sensitivity.csv, because "
                                + "; and ".join(failed) + "."]
                         + ([f"An earlier run's files were renamed {', '.join(stale)}: "
                             "they are not this run's."] if stale else [])
                         + missing + notes, header)
        failed_at.write_text(text, encoding="utf-8")
        print(text)
        print(f"no table written; the summary is in {failed_at}", file=sys.stderr)
        return 1
    for old in args.out.glob("episode_sensitivity*_stale.*"):
        old.unlink()  # an earlier run's, not this one's
    with table.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    text = summarise(rows, notes, header)
    summary_at.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {table} and {summary_at}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
