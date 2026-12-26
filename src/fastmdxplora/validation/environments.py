"""One study description, run in several places, compared field by field.

The claim is that a configuration is the study: hand it to a container on a
cluster, a conda installation on a workstation and a wheel from PyPI, and
the same thing happens. That is checkable, and it is checkable more
precisely than by comparing results, because two of the three artefacts a
run leaves are supposed to be identical regardless of where it ran.

**The resolved configuration must match exactly.** It is every default
filled in, and a default that resolves differently on another machine is
the failure this file exists to catch: the study said one thing and two
machines heard two. A path to one of the run's own files is read relative
to that run's folder, as the run recorded it: the analysis records the
trajectory it read by its whole path, so the same study in two folders
never agreed. A path to anything outside the run is compared whole, and
the result names every setting read this way.

**The input digests must match exactly.** Setup records the SHA-256 of
the structure that entered the run, in ``setup/setup_parameters.json``
(``input.structure.sha256``). Two runs of one study that started from
different bytes are not two runs of one study, whatever their
configurations say. A run with no such record (a sequence input, or no
setup) is reported as not recorded, and its digest is not checked.

**The results must not be expected to match exactly, and saying so is part
of the comparison.** The preparation is seeded by ``setup.random_seed``,
written into ``resolved_config.yml``, so one seed, structure and settings
prepare the same atoms again where the packages that place them are the
same versions. The dynamics repeat their start only where
``simulation.random_seed`` is given, and step for step only as far as the
platform's arithmetic does; across environments the platform and its
builds differ, so the trajectories diverge. The observables are therefore
compared against the spread across environments rather than for equality,
and the reason is carried with the result.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

__all__ = [
    "ENVIRONMENTAL_KEYS",
    "compare_environments",
    "digest_of",
]

#: Keys whose values are about where a run happened rather than what it
#: was. A difference in these is not a difference in the study, and
#: reporting one as a discrepancy would bury the discrepancies that matter
#: under a list of paths.
ENVIRONMENTAL_KEYS = frozenset({
    "output_dir", "output", "run_id", "started_at", "finished_at",
    "hostname", "platform", "device_index", "precision", "threads",
    "version", "versions", "python", "duration_s",
})

#: A setting that holds a seed setup drew where the study gave none. Setup
#: records which it was as `random_seed.drawn` in `setup_parameters.json`;
#: a drawn one differs from place to place by construction, and one the
#: study gave is the study.
DRAWN_SEEDS = {"setup.random_seed": "random_seed"}


def digest_of(path: str | Path) -> str:
    """SHA-256 of a file, for comparing inputs byte for byte."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    """A nested configuration as one level of dotted keys.

    Compared flat because a nested diff reports the outermost block that
    changed, and the useful answer is which setting did.
    """
    out: dict[str, Any] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            out.update(_flatten(item, f"{prefix}{key}."))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            out.update(_flatten(item, f"{prefix}{index}."))
    else:
        out[prefix.rstrip(".")] = value
    return out


def _read_config(run_dir: Path) -> dict[str, Any]:
    for name in ("resolved_config.yml", "resolved_config.yaml"):
        path = run_dir / name
        if path.is_file():
            try:
                import yaml

                return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except ImportError:  # pragma: no cover - yaml is a dependency
                return {}
    return {}


def _manifest(run_dir: Path) -> dict[str, Any]:
    """The run's `manifest.json`, or {}."""
    try:
        record = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _under(path: PurePosixPath, folder: PurePosixPath) -> str | None:
    """``path`` relative to ``folder``, where it is a file or folder in it.
    A ``..`` after the folder may lead out of it, so that is not one; within
    the folder's own name it is the same in both."""
    if not folder.parts or path == folder or not path.is_relative_to(folder):
        return None
    rest = path.relative_to(folder)
    return None if ".." in rest.parts else str(rest)


def _within_the_run(
    run_dir: Path, config: dict[str, Any], flat: dict[str, Any],
) -> dict[str, tuple[str, str]]:
    """The settings naming one of the run's own files: each with the run's
    folder and the path inside it.

    The folder is the one the run recorded, so a run copied elsewhere since
    is read as it was written; where it stands now counts too. A run given
    a relative output recorded that beside whole paths to its files. There
    the folder is found in the path itself, and only before a phase the
    manifest says this run ran: an analysis written to ``run`` of a
    trajectory in another ``run`` read a file of that other one. Paths found
    so in two folders are not one run's own, and are left whole.
    """
    manifest = _manifest(run_dir)
    recorded = [PurePosixPath(str(folder)) for folder in (
        config.get("output"), config.get("output_dir"), manifest.get("output_dir"))
        if folder]
    known = [*recorded, PurePosixPath(run_dir.absolute().as_posix()),
             PurePosixPath(run_dir.resolve().as_posix())]
    relative = [] if any(f.is_absolute() for f in recorded) else [
        f for f in recorded if f.parts]
    phases = manifest.get("phases")
    ran = {str(phase.get("name")) for phase in (phases if isinstance(phases, list) else [])
           if isinstance(phase, dict) and phase.get("status") != "skipped"}

    inside: dict[str, tuple[str, str]] = {}
    worked_out: dict[str, tuple[str, str]] = {}
    for key, value in flat.items():
        if not isinstance(value, str) or "/" not in value:
            continue
        path = PurePosixPath(value)
        for folder in known:
            rest = _under(path, folder)
            if rest is not None:
                inside[key] = (str(folder), rest)
                break
        else:
            if not path.is_absolute():
                continue
            parts = path.parts
            for folder in relative:
                size = len(folder.parts)
                ends = [end for end in range(size + 1, len(parts))
                        if parts[end - size:end] == folder.parts and parts[end] in ran
                        and ".." not in parts[end:]]
                if ends:
                    worked_out[key] = (str(PurePosixPath(*parts[:ends[-1]])),
                                       str(PurePosixPath(*parts[ends[-1]:])))
                    break
    folders = {folder for folder, _ in (*inside.values(), *worked_out.values())
               if folder.startswith("/")}
    if len(folders) == 1:
        inside.update(worked_out)
    return inside


def _input_digest(run_dir: Path) -> str | None:
    """The structure's SHA-256, as setup recorded it, or None.

    Setup writes it in ``setup_parameters.json`` under
    ``input.structure.sha256``; the run's ``manifest.json`` does not carry
    it. A run given `setup_from` is read from the setup it simulated.
    """
    structure = (_setup_record(run_dir).get("input") or {}).get("structure")
    if isinstance(structure, dict) and structure.get("sha256"):
        return str(structure["sha256"])
    return None


def _setup_record(run_dir: Path) -> dict[str, Any]:
    """The run's `setup_parameters.json`, or {}."""
    try:
        from fastmdxplora.simulation.pipeline import setup_records_of

        setup = setup_records_of(run_dir) or run_dir / "setup"
    except Exception:  # noqa: BLE001 - a record to read, not to repair
        setup = run_dir / "setup"
    try:
        record = json.loads((setup / "setup_parameters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _drawn(record: dict[str, Any], entry: str) -> bool:
    said = record.get(entry)
    return isinstance(said, dict) and said.get("drawn") is True


def compare_environments(
    runs: "dict[str, str | Path]",
) -> dict[str, Any]:
    """Compare one study as it ran in several environments.

    ``runs`` maps a name for each environment to that run's directory.

    ``read_within_the_run`` in the result holds each setting whose whole
    values differ and that names a file of the run itself, with the run's
    folder and the path inside it for every environment read so. It is a
    study difference as well where those paths differ, or where another
    environment's value lies outside its run.
    """
    if len(runs) < 2:
        return {"agreed": None, "refused": (
            f"{len(runs)} environment(s) given, and a comparison across "
            "environments needs at least two."
        )}

    configs: dict[str, dict[str, Any]] = {}
    digests: dict[str, str | None] = {}
    records: dict[str, dict[str, Any]] = {}
    own: dict[str, dict[str, tuple[str, str]]] = {}
    missing: list[str] = []
    for name, directory in runs.items():
        path = Path(directory)
        config = _read_config(path)
        if not config:
            missing.append(name)
            continue
        configs[name] = _flatten(config)
        own[name] = _within_the_run(path, config, configs[name])
        digests[name] = _input_digest(path)
        records[name] = _setup_record(path)

    if len(configs) < 2:
        return {"agreed": None, "refused": (
            "No resolved configuration was found for "
            + ", ".join(missing)
            + ". A run writes one; a directory without it is not a run this "
            "can compare."
        )}

    keys = set().union(*(set(c) for c in configs.values()))
    study_differences: dict[str, dict[str, Any]] = {}
    environmental: dict[str, dict[str, Any]] = {}
    read_within: dict[str, dict[str, dict[str, str]]] = {}
    for key in sorted(keys):
        values = {name: config.get(key) for name, config in configs.items()}
        if len({json.dumps(v, sort_keys=True, default=str)
                for v in values.values()}) == 1:
            continue
        leaf = key.split(".")[-1]
        drawn = key in DRAWN_SEEDS and all(
            _drawn(records.get(name) or {}, DRAWN_SEEDS[key]) for name in configs)
        if leaf in ENVIRONMENTAL_KEYS or drawn:
            environmental[key] = values
            continue
        inside = {name: own[name][key] for name in configs if key in own[name]}
        if inside:
            read_within[key] = {name: {"folder": folder, "path": rest}
                                for name, (folder, rest) in inside.items()}
        if len(inside) != len(configs) or len({rest for _, rest in inside.values()}) != 1:
            study_differences[key] = values

    unique_digests = {d for d in digests.values() if d is not None}
    digests_agree = len(unique_digests) <= 1
    unknown_digests = [n for n, d in digests.items() if d is None]

    return {
        "environments": sorted(configs),
        "agreed": not study_differences and digests_agree,
        "study_differences": study_differences,
        "environmental_differences": environmental,
        "read_within_the_run": read_within,
        "input_digest": {
            "agree": digests_agree,
            "digests": digests,
            "not_recorded_for": unknown_digests,
        },
        "missing_configuration": missing,
        "what_is_not_compared": (
            "Results. The preparation is seeded by setup.random_seed, so "
            "one seed, structure and settings prepare the same atoms again "
            "where the packages that place them are the same versions. The "
            "dynamics repeat their start only where simulation.random_seed "
            "is given, and step for step only as far as the platform's "
            "arithmetic does; across environments the platform and its "
            "builds differ, so the trajectories diverge, and their "
            "observables should agree within the spread between replicas, "
            "not exactly."
        ),
        "refused": None,
    }
