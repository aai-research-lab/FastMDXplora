"""The numbers behind an analysis's other figures, for the GUI to plot them
in the page's own colours.

The Analysis page plots an analysis's own series from its numbers
(:mod:`fastmdxplora.gui.series`); every other figure was the picture the
analysis wrote, white in a dark page, with nothing to point at. This reads
the data each of those figures was plotted from and gives it in the shape
of the figure, so the page can plot it as the analysis did, in the scheme's
colours, with each value, time and frame under the pointer:

- secondary structure, residue against time, each cell its class;
- clustering: each frame's cluster over time, the clusters' populations,
  the hierarchy, and the RMSD between frames;
- a projection (PCA, t-SNE, UMAP) coloured by time, and its free-energy
  landscape;
- the backbone dihedrals' density over the Ramachandran plane;
- how tightly each thermodynamic observable is known, as a bar each;
- the three principal moments of inertia over time;
- the residues most often in contact with the ligand, and the interactions
  that hold it, each with the share of frames it was present in.

Only what the analysis wrote is read, and a figure whose numbers are not
there keeps its picture. The frame and time of each frame analysed are
taken as the analysis loaded the trajectory (its stride and first frame).
"""

from __future__ import annotations

import csv
import json
import math
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from fastmdxplora import record_access as _records

__all__ = ["figure_payload", "FIGURES"]

#: The figures plotted here, by their path in the study.
FIGURES = re.compile(
    r"^analysis/(?:"
    r"(?P<ss>ss)/ss"
    r"|cluster/cluster_(?P<cluster>[a-z]+)(?P<cluster_part>_counts|_dendrogram)?"
    r"|cluster/(?P<matrix>cluster_rmsd_matrix)"
    r"|dimred/dimred_(?P<dimred>[a-z]+)(?P<landscape>_landscape)?"
    r"|(?P<dihedrals>dihedrals)/dihedrals"
    r"|(?P<thermodynamics>thermodynamics)/thermodynamics"
    r"|(?P<inertia>moments_of_inertia)/moments_of_inertia"
    r"|(?P<contacts>pl_contacts)/pl_contacts"
    r"|(?P<interactions>pl_interactions)/pl_interactions"
    r")\.png$")

#: More points than a plot on a page can show; longer is thinned evenly.
MOST_POINTS = 5000
#: More cells a side than a map on a page can show; larger is averaged in
#: blocks.
MOST_CELLS = 200
#: More frames than a secondary-structure map is given across.
MOST_COLUMNS = 1500
#: A hierarchy of more frames is shown to this many of its last merges.
MOST_LEAVES = 400

#: The three classes secondary structure is shown in, from DSSP's codes as
#: the analysis groups them (``ss.HELIX_CODES``, ``ss.STRAND_CODES``).
SS_CLASSES = (("H", "Helix"), ("E", "β-strand"), ("C", "Coil/Other"))
_HELIX = frozenset("HGI")
_STRAND = frozenset("EB")


def figure_payload(root: str | Path, figure: str) -> dict[str, Any]:
    """The numbers of one figure, in its shape, or why there are none."""
    root = Path(root)
    found = FIGURES.fullmatch(figure or "")
    if not found:
        return {"ok": False, "reason": "not a figure plotted here"}
    try:
        if found["ss"]:
            payload = _secondary_structure(root)
        elif found["matrix"]:
            payload = _rmsd_matrix(root)
        elif found["cluster"]:
            method, part = found["cluster"], found["cluster_part"]
            if part == "_counts":
                payload = _populations(root, method)
            elif part == "_dendrogram":
                payload = _hierarchy(root, method)
            else:
                payload = _cluster_labels(root, method)
        elif found["dimred"]:
            payload = (_landscape(root, found["dimred"]) if found["landscape"]
                       else _projection(root, found["dimred"]))
        elif found["thermodynamics"]:
            payload = _thermodynamics(root)
        elif found["inertia"]:
            payload = _moments(root)
        elif found["contacts"]:
            payload = _contacts(root)
        elif found["interactions"]:
            payload = _interactions(root)
        else:
            payload = _ramachandran(root)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        return {"ok": False, "reason": f"its numbers could not be read: {exc}"}
    if payload is None:
        return {"ok": False, "reason": "the analysis wrote no numbers for it"}
    if found["matrix"]:
        # Cached matrix values retain source identities; whether those frames
        # belong to the currently played trajectory is live study metadata.
        payload = dict(payload, linked=_linked(root))
    if found["matrix"] or found["cluster"]:
        # Said below the chart, as below the figure: the clustering took
        # every k-th frame (`max_frames`), and a count of 5,000 frames read
        # as the whole of a run of 10,000.
        note = cluster_stride_said(root, the_map=bool(found["matrix"]))
        if note:
            payload = dict(payload, figure_note=note)
    return {"ok": True, "figure": figure, **payload}


def cluster_stride_said(root: Path, the_map: bool = False) -> str:
    """That the clustering took every k-th frame, and what clusters every
    frame, as its record says it (``findings.populations.said``, and for
    the map ``findings.matrix.stride_said``), without the record's code
    marks, which a page showed as they are; "" where it clustered every
    frame, or its record does not say."""
    try:
        record = json.loads(_records.read_text(root / "analysis" / "cluster" / "options.json",
                                               encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    findings = record.get("findings") if isinstance(record, dict) else None
    counted = findings.get("populations") if isinstance(findings, dict) else None
    said = counted.get("said") if isinstance(counted, dict) else None
    mapped = findings.get("matrix") if isinstance(findings, dict) else None
    if the_map and isinstance(mapped, dict) and mapped.get("stride_said"):
        said = mapped["stride_said"]
    return str(said).replace("`", "") if said else ""


# ---------------------------------------------------------------------------
# The clock of the frames analysed
# ---------------------------------------------------------------------------

def _clock(root: Path, indices: list[int]) -> tuple[list[int], list[float], str]:
    """The trajectory frame and time (ns) of each frame analysed, by its
    index among the frames loaded, or the frame where no clock is kept."""
    from fastmdxplora.gui.series import _json, _non_negative_int, _positive_int

    manifest = _json(root / "analysis" / "analysis_manifest.json")
    loaded = manifest.get("load_kwargs") if isinstance(manifest.get("load_kwargs"), dict) else {}
    stride = _positive_int(loaded.get("stride")) or 1
    first = _non_negative_int(loaded.get("first")) or 0
    from fastmdxplora.simulation.runner import chose_its_own_step

    # A run whose integrator chose its own step has no clock, whatever an
    # analysis made before that was known recorded.
    interval = (None if chose_its_own_step(Path(root) / "simulation")
                else loaded.get("saving_interval_ps"))
    timed = isinstance(interval, (int, float)) and not isinstance(interval, bool) and interval > 0
    recorded = manifest.get("frame_times_ps")
    if timed and isinstance(recorded, list) and recorded and all(
            isinstance(t, (int, float)) for t in recorded) and max(indices, default=0) < len(recorded):
        frames = [int(round(float(recorded[k]) / float(interval))) - 1 for k in indices]
        return frames, [round(float(recorded[k]) / 1000.0, 12) for k in indices], "Time (ns)"
    frames = [(first + k) * stride for k in indices]
    if timed:
        return frames, [round((f + 1) * float(interval) / 1000.0, 12) for f in frames], "Time (ns)"
    return frames, [float(f) for f in frames], "Frame"


def _linked(root: Path) -> bool:
    from fastmdxplora.gui.series import _json, _of_the_played_trajectory

    return _of_the_played_trajectory(root, _json(root / "analysis" / "analysis_manifest.json"))


@contextmanager
def _npz(path: Path) -> Iterator[Any]:
    """An ``.npz`` the analysis wrote, opened as every record here is
    (`record_access`), so a confined read holds it to the study."""
    import numpy as np

    with _records.open_text(path, encoding="latin-1") as stream:
        with np.load(stream.buffer, allow_pickle=False) as found:
            yield found


def _table(path: Path) -> list[dict[str, str]]:
    with _records.open_text(path, newline="", encoding="utf-8") as fh:
        return [row for row in csv.DictReader(line for line in fh if not line.startswith("#"))]


def _thinned(n: int, most: int) -> list[int]:
    every = max(1, math.ceil(n / most))
    return list(range(0, n, every))


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _grid(values: Any) -> list[list[float | None]]:
    """A 2-D array as rows, an empty or undefined cell as null."""
    return [[(float(f"{float(v):.5g}") if math.isfinite(float(v)) else None) for v in row]
            for row in values]


def _options(root: Path, analysis: str) -> dict[str, Any]:
    try:
        record = json.loads(_records.read_text(root / "analysis" / analysis / "options.json",
                                               encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    options = record.get("options") if isinstance(record, dict) else None
    return options if isinstance(options, dict) else {}


#: Payloads read from a large file, kept by the file's size and time written.
_NOT_KEPT = object()
_KEPT: dict[str, tuple[tuple[int, int], Any]] = {}
_KEPT_LOCK = threading.Lock()


def _kept(path: Path) -> Any:
    """What was read from ``path`` before, unless it has changed since; None
    where it does not exist."""
    try:
        seen = _records.stat(path)
    except OSError:
        return None
    with _KEPT_LOCK:
        found = _KEPT.get(str(path))
    if found and found[0] == (seen.st_size, seen.st_mtime_ns):
        return found[1]
    return _NOT_KEPT


def _keep(path: Path, payload: Any) -> None:
    try:
        seen = _records.stat(path)
    except OSError:
        return
    with _KEPT_LOCK:
        if len(_KEPT) > 64:
            _KEPT.clear()
        _KEPT[str(path)] = ((seen.st_size, seen.st_mtime_ns), payload)


# ---------------------------------------------------------------------------
# Secondary structure
# ---------------------------------------------------------------------------

def _secondary_structure(root: Path) -> dict[str, Any] | None:
    path = root / "analysis" / "ss" / "ss.dat"
    if not _records.is_file(path):
        return None
    with _records.open_text(path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(line for line in fh if not line.startswith("#"))
        header = next(reader, None)
        rows = [row for row in reader if row]
    if not header or not rows or header[0] != "frame":
        return None
    residues = header[1:]
    keep = _thinned(len(rows), MOST_COLUMNS)
    indices = [int(float(rows[i][0])) for i in keep]
    frames, x, x_label = _clock(root, indices)

    def letter(code: str) -> str:
        code = (code or " ").strip()[:1] or " "
        return "H" if code in _HELIX else "E" if code in _STRAND else "C"

    states = ["".join(letter(code) for code in rows[i][1:1 + len(residues)]) for i in keep]
    return {
        "kind": "states", "title": "Secondary structure (DSSP)",
        "x": x, "x_label": x_label, "frames": frames, "linked": _linked(root),
        "residues": residues, "entities": _residue_entities(root, residues),
        "y_label": "Residue", "states": states,
        "classes": [{"code": code, "label": label} for code, label in SS_CLASSES],
        "thinned": len(rows) if len(keep) < len(rows) else None,
    }


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------

def _cluster_labels(root: Path, method: str) -> dict[str, Any] | None:
    path = root / "analysis" / "cluster" / f"cluster_{method}.dat"
    if not _records.is_file(path):
        return None
    rows = _table(path)
    if not rows:
        return None
    keep = _thinned(len(rows), MOST_POINTS)
    indices = [int(float(rows[i]["frame"])) for i in keep]
    frames, x, x_label = _clock(root, indices)
    labels = [int(float(rows[i]["cluster"])) for i in keep]
    return {
        "kind": "labels", "method": method,
        "title": f"Conformational clustering ({method})",
        "x": x, "x_label": x_label, "frames": frames, "linked": _linked(root),
        "labels": labels, "clusters": sorted(set(labels)), "y_label": "Cluster",
        "thinned": len(rows) if len(keep) < len(rows) else None,
    }


def _populations(root: Path, method: str) -> dict[str, Any] | None:
    folder = root / "analysis" / "cluster"
    table = folder / f"cluster_{method}_populations.csv"
    counts: dict[int, int] = {}
    if _records.is_file(folder / f"cluster_{method}.dat"):
        for row in _table(folder / f"cluster_{method}.dat"):
            label = int(float(row["cluster"]))
            counts[label] = counts.get(label, 0) + 1
    total = sum(counts.values())
    clusters: list[dict[str, Any]] = []
    if _records.is_file(table):
        for row in _table(table):
            medoid = _number(row.get("medoid_frame"))
            # The medoid is numbered among the frames analysed; the Viewer
            # and the reader number the trajectory's.
            frame = _clock(root, [int(medoid)])[0][0] if medoid is not None else None
            clusters.append({
                "cluster": int(float(row["cluster"])), "frames": int(float(row["frames"])),
                "fraction": _number(row.get("fraction")),
                "medoid_frame": frame, "medoid_time_ns": _number(row.get("medoid_time_ns")),
            })
    listed = {c["cluster"] for c in clusters}
    tabled = bool(clusters)
    # Noise has no medoid and no row in the table, but is a bar of the figure.
    for label, count in sorted(counts.items()):
        if label not in listed and (label == -1 or not tabled):
            clusters.append({"cluster": label, "frames": count,
                             "fraction": count / total if total else None,
                             "medoid_frame": None, "medoid_time_ns": None})
    if not clusters:
        return None
    clusters.sort(key=lambda c: c["cluster"])
    return {"kind": "bars", "method": method, "title": f"Cluster populations ({method})",
            "clusters": clusters, "x_label": "Cluster", "y_label": "Frames",
            "linked": _linked(root)}


def _hierarchy(root: Path, method: str) -> dict[str, Any] | None:
    """The hierarchy as SciPy lays it out, each merge below the cut that
    gives the clusters asked for in the colour of the cluster most of its
    frames were put in."""
    import numpy as np

    folder = root / "analysis" / "cluster"
    path = folder / f"{method}_linkage.npy"
    if not _records.is_file(path):
        return None
    from scipy.cluster.hierarchy import dendrogram

    with _records.open_text(path, encoding="latin-1") as stream:
        z = np.load(stream.buffer, allow_pickle=False)
    if z.ndim != 2 or z.shape[1] != 4 or z.shape[0] < 1:
        return None
    n = z.shape[0] + 1
    asked = _options(root, "cluster").get("n_clusters")
    k = int(asked) if isinstance(asked, (int, float)) and not isinstance(asked, bool) else 0
    # Midway between the merge that leaves k clusters and the one that
    # would leave k - 1, so the line lies on no merge.
    cut = (float(z[-k, 2]) + float(z[-(k - 1), 2])) / 2 if 2 <= k <= n - 1 else None
    truncated = n > MOST_LEAVES
    # Each link is named by its merge, so its colour is its merge's however
    # SciPy lays the links out (ties and truncation included).
    laid = dendrogram(
        z, no_plot=True, link_color_func=lambda node: str(node - n),
        truncate_mode="lastp" if truncated else None, p=MOST_LEAVES if truncated else 30,
    )
    labels: list[int] | None = None
    if _records.is_file(folder / f"cluster_{method}.dat"):
        rows = _table(folder / f"cluster_{method}.dat")
        if len(rows) == n:
            labels = [int(float(row["cluster"])) for row in rows]
    if labels is None and cut is not None:
        from scipy.cluster.hierarchy import fcluster

        labels = [int(v) - 1 for v in fcluster(z, k, criterion="maxclust")]
    groups = _merge_groups(z, cut, labels) if cut is not None else [None] * (n - 1)
    return {
        "kind": "dendrogram", "method": method, "title": "Hierarchical clustering dendrogram",
        "icoord": [[round(v, 3) for v in row] for row in laid["icoord"]],
        "dcoord": [[round(v, 6) for v in row] for row in laid["dcoord"]],
        "groups": [groups[int(merge)] for merge in laid["color_list"]],
        "leaves": len(laid["leaves"]), "frames": n, "truncated": truncated,
        "cut": cut, "x_label": "Frame", "y_label": "Distance",
        # The merges' heights are the linkage's distance: RMSD, or Ward's
        # distance between the points, in nm either way.
        "unit": "nm",
    }


def _merge_groups(z: Any, cut: float, labels: list[int]) -> list[int | None]:
    """For each merge below the cut, the cluster most of its frames were
    put in, and None for each above it."""
    n = z.shape[0] + 1
    members: list[list[int]] = [[i] for i in range(n)]
    found: list[int | None] = []
    for row in z:
        merged = members[int(row[0])] + members[int(row[1])]
        members.append(merged)
        if float(row[2]) >= cut:
            found.append(None)
            continue
        counts: dict[int, int] = {}
        for leaf in merged:
            counts[labels[leaf]] = counts.get(labels[leaf], 0) + 1
        found.append(max(counts, key=lambda key: (counts[key], -key)))
    return found


#: About how much of an older study's whole matrix is held at a time, read
#: from its archive a quarter of a megabyte at a time (a larger read of a compressed
#: member takes three or four times what it returns while it inflates).
READ_BYTES = 2 * 2**20
PIECE_BYTES = 2**18


def _block_means_read(found: Any) -> tuple[Any, int, int]:
    """An older study's whole matrix (no ``block`` saved), averaged in blocks
    of frames to at most :data:`MOST_CELLS` cells as it is read, a few rows
    at a time from the archive (:data:`READ_BYTES`), every frame weighing
    the same, the last block what is left: the means, the block, the
    frames. ``(None, 1, 0)`` where it is not a square matrix; read whole
    where its header is not one read here (a Fortran-ordered array)."""
    import numpy as np

    with found.zip.open("rmsd_nm.npy") as stream:
        version = np.lib.format.read_magic(stream)
        read_header = (np.lib.format.read_array_header_1_0 if version == (1, 0)
                       else np.lib.format.read_array_header_2_0)
        shape, fortran, dtype = read_header(stream)
        if len(shape) != 2 or shape[0] != shape[1] or dtype.hasobject:
            return None, 1, 0
        n = int(shape[0])
        further = max(1, math.ceil(n / MOST_CELLS))
        if fortran:
            pieces: Any = [np.asarray(found["rmsd_nm"], dtype=np.float32)]
        else:
            row_bytes = n * dtype.itemsize
            # Whole blocks of rows at a time, so each piece's blocks line up.
            chunk = max(1, READ_BYTES // max(row_bytes * further, 1)) * further

            def rows_of() -> Iterator[Any]:
                left = n
                while left > 0:
                    take = min(chunk, left)
                    rows = np.empty((take, n), dtype=dtype)
                    into, at = memoryview(rows).cast("B"), 0
                    while at < into.nbytes:
                        piece = stream.read(min(PIECE_BYTES, into.nbytes - at))
                        if not piece:
                            from fastmdxplora.refusals import StudyError

                            raise StudyError(
                                "The clustering's matrix file ends before its rows do.",
                                code="analysis.data.absent", analysis="cluster",
                                needs="cluster_rmsd_matrix.npz")
                        into[at:at + len(piece)] = piece
                        at += len(piece)
                    yield rows
                    left -= take

            pieces = rows_of()
        starts = np.arange(0, n, further)
        sizes = np.diff(np.append(starts, n)).astype(np.float64)
        summed = np.zeros((starts.size, starts.size), dtype=np.float64)
        first = 0
        for rows in pieces:
            # Summed in the file's own type (a sum of a block's few values),
            # then carried on in float64: a dtype here would copy the rows.
            columns = np.add.reduceat(rows, starts, axis=1).astype(np.float64)
            local = np.arange(0, rows.shape[0], further)
            summed[first // further:first // further + local.size] += np.add.reduceat(
                columns, local, axis=0)
            first += rows.shape[0]
    return (summed / np.outer(sizes, sizes)).astype(np.float32), further, n


def _rmsd_matrix(root: Path) -> dict[str, Any] | None:
    """The clustering's map of time against time, from the file the analysis
    wrote and plotted its own figure from.

    It holds the matrix averaged in blocks of ``block`` clustered frames (the
    last block takes what is left), with every clustered frame's index and
    time; a study clustered before kept the whole matrix there, with no
    ``block``, and is read as blocks of one. Past :data:`MOST_CELLS` cells it
    is averaged again, each cell weighted by the frames it holds.
    """
    import numpy as np

    path = root / "analysis" / "cluster" / "cluster_rmsd_matrix.npz"
    kept = _kept(path)
    if kept is not _NOT_KEPT:
        return kept
    payload = None
    with _npz(path) as found:
        times = np.asarray(found["time_ns"], dtype=float) if "time_ns" in found.files else None
        loaded = np.asarray(found["frames"], dtype=int) if "frames" in found.files else None
        saved_block = int(found["block"]) if "block" in found.files else 1
        if saved_block > 1:
            # At most about a thousand cells across: read whole.
            values = np.asarray(found["rmsd_nm"], dtype=np.float32)
        else:
            # A study clustered before kept the whole matrix here: averaged
            # as it is read, a few rows at a time, so a 31,000-frame matrix
            # (3.8 GB) is neither held whole nor copied.
            values, block, n = _block_means_read(found)
    if saved_block > 1:
        cells = values.shape[0]
        n = loaded.size if loaded is not None else cells
        fits = (values.ndim == 2 and cells >= 2 and values.shape[1] == cells
                and -(-n // saved_block) == cells)
        further = max(1, math.ceil(cells / MOST_CELLS)) if fits else 1
        if fits and further > 1:
            # Averaged in blocks of cells, in float32, each cell weighted by
            # its frames (the last block holds what is left).
            weights = np.full(cells, float(saved_block), dtype=np.float32)
            weights[-1] = float(n - saved_block * (cells - 1))
            starts = np.arange(0, cells, further)
            rows = np.add.reduceat(values * weights[:, None], starts, axis=0)
            rows *= weights[None, :]
            summed = np.add.reduceat(weights, starts)
            values = np.add.reduceat(rows, starts, axis=1) / np.outer(summed, summed)
        block = saved_block * further
    else:
        fits = values is not None and n >= 2
    if fits:
        # `frames` in this file count the frames the analysis loaded (after
        # its first frame and stride); the clock turns them into the
        # trajectory's own frames, as for a series. Where the file's frames
        # do not fit its cells, no cell names its frames.
        agrees = loaded is None or (loaded.ndim == 1 and len(loaded) == n)
        timed = (agrees and times is not None and len(times) == n
                 and bool(np.all(np.isfinite(times))))
        source_frames = None
        if agrees:
            indices = loaded.tolist() if loaded is not None else list(range(n))
            source_frames = _clock(root, indices)[0]
        if timed:
            axis = times
        elif source_frames is not None:
            axis = np.asarray(source_frames, dtype=float)
        else:
            axis = np.arange(n, dtype=float)
        step = float(np.median(np.diff(axis))) if n > 1 else 1.0
        shown = math.ceil(n / block)
        groups = None
        if source_frames is not None:
            groups = []
            for start in range(0, n, block):
                group = source_frames[start:min(n, start + block)]
                groups.append({"first": int(group[0]), "last": int(group[-1]),
                               "count": len(group)})
        payload = {
            "kind": "matrix", "title": "RMSD between frames",
            "values": _grid(values),
            # Each cell is `block` frames wide, the last one too.
            "extent": [float(axis[0]) - step / 2, float(axis[0]) + (shown * block - 0.5) * step],
            "axis_label": "Time (ns)" if timed else "Frame", "label": "RMSD", "unit": "nm",
            "frames": source_frames if block == 1 else None,
            "frame_groups": groups if block > 1 else None,
            "block": block if block > 1 else None, "low": 0.0,
        }
    _keep(path, payload)
    return payload


# ---------------------------------------------------------------------------
# Projections
# ---------------------------------------------------------------------------

_METHOD_WORDS = {"pca": ("PCA", "PC"), "tica": ("tICA", "IC"), "tsne": ("t-SNE", "t-SNE"),
                 "umap": ("UMAP", "UMAP")}


def _axes_of(root: Path, method: str) -> list[str]:
    """Each component's name, with the share of the variance it carries
    where the method records one (PCA)."""
    word = _METHOD_WORDS.get(method, (method.upper(), method.upper()))[1]
    ratio = None
    path = root / "analysis" / "dimred" / f"dimred_{method}_modes.npz"
    if _records.is_file(path):
        try:
            with _npz(path) as found:
                if "ratio" in found.files:
                    ratio = [float(v) for v in found["ratio"]]
        except (OSError, ValueError):
            ratio = None
    names = []
    for i in range(2):
        share = f" ({100 * ratio[i]:.1f}%)" if ratio and i < len(ratio) else ""
        names.append(f"{word} {i + 1}{share}")
    return names


def _projection(root: Path, method: str) -> dict[str, Any] | None:
    path = root / "analysis" / "dimred" / f"dimred_{method}.dat"
    if not _records.is_file(path):
        return None
    rows = _table(path)
    if not rows or "component_1" not in rows[0] or "component_2" not in rows[0]:
        return None
    keep = _thinned(len(rows), MOST_POINTS)
    indices = [int(float(rows[i]["frame"])) for i in keep]
    frames, t, t_label = _clock(root, indices)
    x = [_number(rows[i]["component_1"]) for i in keep]
    y = [_number(rows[i]["component_2"]) for i in keep]
    words = _METHOD_WORDS.get(method, (method.upper(), method.upper()))[0]
    unit = "nm" if method == "pca" else ""
    return {
        "kind": "projection", "method": method,
        "title": f"Dimensionality reduction ({words})",
        "x": x, "y": y, "t": t, "t_label": t_label, "frames": frames,
        "axes": _axes_of(root, method), "unit": unit, "linked": _linked(root),
        "thinned": len(rows) if len(keep) < len(rows) else None,
        "figure_note": _mds_refused(root),
    }


def _mds_refused(root: Path) -> str:
    """The methods refused for memory beside a projection that ran, one
    short line each (:func:`fastmdxplora.analysis.dimred.refused_notes`):
    the card carried each refusal's whole text, the cgroup's path in it, a
    paragraph under the figure. The whole text is in the record and the
    report. A record of MDS refused alone (``mds_refused``, before each
    method was recorded) is said as MDS's matrix."""
    from fastmdxplora.analysis.dimred import refused_notes

    try:
        record = json.loads(_records.read_text(root / "analysis" / "dimred" / "options.json",
                                               encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    findings = record.get("findings") if isinstance(record, dict) else None
    if not isinstance(findings, dict):
        return ""
    refused = findings.get("methods_refused")
    refused = dict(refused) if isinstance(refused, dict) else {}
    if isinstance(findings.get("mds_refused"), dict) and "mds" not in refused:
        refused = {"mds": {}, **refused}
    return "\n".join(refused_notes(refused))


def _landscape(root: Path, method: str) -> dict[str, Any] | None:
    import numpy as np

    path = root / "analysis" / "dimred" / f"dimred_{method}_landscape.npz"
    if not _records.is_file(path):
        return None
    with _npz(path) as found:
        energy = np.asarray(found["free_energy"], dtype=float)
        edges = [k for k in found.files if k.startswith("edges_")]
        if len(edges) < 2:
            return None
        edges.sort()
        ex = [float(v) for v in found[edges[0]]]
        ey = [float(v) for v in found[edges[1]]]
        unit = str(found["unit"]) if "unit" in found.files else "kJ/mol"
    words = _METHOD_WORDS.get(method, (method.upper(), method.upper()))[0]
    axes = _axes_of(root, method)
    if method == "pca":
        axes = [f"{name}, nm" for name in axes]
    # energy[i, j] is bin i along the first component, j along the second.
    return {
        "kind": "landscape", "method": method, "title": f"Free-energy landscape ({words})",
        "values": _grid(energy.T), "edges_x": ex, "edges_y": ey,
        "axes": axes, "label": "Free energy", "unit": unit, "low": 0.0,
    }


# ---------------------------------------------------------------------------
# Backbone dihedrals
# ---------------------------------------------------------------------------

def _ramachandran(root: Path) -> dict[str, Any] | None:
    import numpy as np
    import pandas as pd

    path = root / "analysis" / "dihedrals" / "dihedrals.dat"
    kept = _kept(path)
    if kept is not _NOT_KEPT:
        return kept
    asked = _options(root, "dihedrals").get("bins")
    bins = int(asked) if isinstance(asked, (int, float)) and not isinstance(asked, bool) \
        and 4 <= asked <= 360 else 72
    counts = np.zeros((bins, bins))
    pairs = 0
    # Read in pieces, two columns of float32: a long run of a large protein
    # writes millions of rows.
    with _records.open_text(path, encoding="utf-8", newline="") as stream:
        for piece in pd.read_csv(stream, usecols=["phi_deg", "psi_deg"], dtype="float32",
                                 comment="#", chunksize=500_000):
            both = piece.dropna().to_numpy()
            if not len(both):
                continue
            found, _, _ = np.histogram2d(both[:, 0], both[:, 1], bins=bins,
                                         range=[[-180, 180], [-180, 180]])
            counts += found
            pairs += len(both)
    payload = None
    if pairs:
        payload = {
            "kind": "density", "title": "Backbone dihedrals (Ramachandran)",
            "values": _grid(np.log1p(counts.T)),
            "edges_x": list(np.linspace(-180, 180, bins + 1)),
            "edges_y": list(np.linspace(-180, 180, bins + 1)),
            "axes": ["φ (degrees)", "ψ (degrees)"], "label": "log(1 + count)", "unit": "",
            "low": 0.0, "guides": [0.0], "ticks": [-180, -90, 0, 90, 180], "pairs": pairs,
        }
    _keep(path, payload)
    return payload


# ---------------------------------------------------------------------------
# Bars, one a row: thermodynamics, contacts, interactions
# ---------------------------------------------------------------------------

#: As many rows as the analyses' own figures give.
MOST_BARS = 20

#: What each thermodynamic observable is called on the page.
_OBSERVABLES = {
    "density": "Density", "potential_energy": "Potential energy",
    "kinetic_energy": "Kinetic energy", "total_energy": "Total energy",
    "temperature": "Temperature", "volume": "Box volume",
}


def _findings(root: Path, analysis: str) -> dict[str, Any]:
    from fastmdxplora.gui.series import _json

    found = _json(root / "analysis" / analysis / "options.json").get("findings")
    return found if isinstance(found, dict) else {}


def _percent(fraction: float) -> str:
    return f"{fraction * 100:.0f}%" if fraction >= 0.1 else f"{fraction * 100:.1f}%"


def _thermodynamics(root: Path) -> dict[str, Any] | None:
    """Each observable's standard error as a share of its mean, as the
    analysis plots it: one scale for an energy and a density, so the bars
    say how tightly each is known rather than how large it is."""
    path = root / "analysis" / "thermodynamics" / "thermodynamics.dat"
    if not _records.is_file(path):
        return None
    record = _findings(root, "thermodynamics").get("thermodynamics")
    record = record if isinstance(record, dict) else {}
    # Withheld as every page reads it: an earlier version's verdict too.
    from fastmdxplora.statistics import withheld_reason

    bars = []
    for row in _table(path):
        key = str(row.get("observable") or "")
        mean, error = _number(row.get("mean")), _number(row.get("standard_error"))
        if not key or mean is None or error is None:
            continue
        samples = _number(row.get("effective_samples"))
        entry = record.get(key) if isinstance(record.get(key), dict) else {}
        if withheld_reason(entry) or not math.isfinite(error):
            # Not determined, as the table above it says: no error to plot.
            # The card plotted one for every mean the table called not
            # determined, its note saying otherwise.
            continue
        unit = str(entry.get("units") or "")
        share = error / abs(mean) * 100.0 if mean else 0.0
        name = _OBSERVABLES.get(key, key.replace("_", " ").capitalize())
        from fastmdxplora.statistics import with_its_error

        said = [name, f"{with_its_error(mean, error)} {unit}".rstrip(),
                f"standard error {share:.2g}% of the mean"]
        if samples is not None:
            said.append(f"{samples:.0f} independent samples")
        bars.append({"label": name, "value": share, "said": said})
    # What was not measured, and why, under the bars.
    # A constant volume's density and volume are recorded as the value the
    # setup fixed, not as a mean.
    apart = [f"{_OBSERVABLES.get(k, k)}: held constant by the run, not sampled"
             if "value" in v else f"{_OBSERVABLES.get(k, k)}: not determined"
             for k, v in record.items()
             if isinstance(v, dict) and withheld_reason(v)
             and _OBSERVABLES.get(k, k) not in [b["label"] for b in bars]]
    if not bars and not apart:
        return None
    return {"kind": "hbars", "title": "Thermodynamic observables",
            "x_label": "Standard error, per cent of the mean", "x_low": 0.0,
            "bars": bars, "note": "; ".join(apart)}


def _contacts(root: Path) -> dict[str, Any] | None:
    """The residues most often in contact with the ligand, the most first."""
    path = root / "analysis" / "pl_contacts" / "pl_contacts_per_residue.csv"
    if not _records.is_file(path):
        return None
    rows = [(str(r.get("residue") or ""), _number(r.get("contact_frequency"))) for r in _table(path)]
    rows = sorted([(name, f) for name, f in rows if name and f is not None],
                  key=lambda row: row[1], reverse=True)
    if not rows:
        return {"kind": "hbars", "title": "Protein-ligand contact frequency by residue",
                "x_label": "Contact frequency (fraction of frames)", "x_low": 0.0, "x_high": 1.0,
                "bars": [], "note": "No protein-ligand contacts detected."}
    names = [name for name, _ in rows[:MOST_BARS]]
    entities = _residue_entities(root, names)
    bars = [{"label": name, "value": f, "entity": entity,
             "said": [name, f"in contact in {_percent(f)} of frames"]}
            for (name, f), entity in zip(rows[:MOST_BARS], entities)]
    note = (f"The {MOST_BARS} most often in contact of {len(rows)} residues."
            if len(rows) > MOST_BARS else "")
    return {"kind": "hbars", "title": "Protein-ligand contact frequency by residue",
            "x_label": "Contact frequency (fraction of frames)", "x_low": 0.0, "x_high": 1.0,
            "bars": bars, "note": note}


def _interactions(root: Path) -> dict[str, Any] | None:
    """The interactions that hold the ligand, each an atom pair, by the
    share of frames it was present in, with its error; one seen in fewer
    than five separate episodes hollow, as the analysis plots it."""
    path = root / "analysis" / "pl_interactions" / "pl_interactions.dat"
    if not _records.is_file(path):
        return None
    from fastmdxplora.analysis.pl_interactions import _row_label

    class _Row:
        def __init__(self, row: dict[str, str]) -> None:
            self.kind = row.get("kind") or ""
            self.residue = row.get("residue") or ""
            self.protein_atom_name = row.get("protein_atom_name") or None
            self.ligand_atom_name = row.get("ligand_atom_name") or None

    rows = [r for r in _table(path) if _number(r.get("occupancy")) is not None]
    rows.sort(key=lambda r: _number(r.get("occupancy")) or 0.0, reverse=True)
    shown = rows[:MOST_BARS]
    entities = _residue_entities(root, [str(row.get("residue") or "") for row in shown])
    bars = []
    for row, entity in zip(shown, entities):
        occupancy = _number(row.get("occupancy")) or 0.0
        error = _number(row.get("standard_error"))
        present, total = _number(row.get("frames_present")), _number(row.get("frames_total"))
        episodes = _number(row.get("episodes"))
        well = str(row.get("well_sampled") or "").strip().lower() in ("true", "1", "yes")
        label = _row_label(_Row(row))
        said = [label, f"present in {_percent(occupancy)} of frames"
                + (f" ({present:.0f} of {total:.0f})" if present is not None and total else "")]
        if error is not None:
            said.append(f"\u00b1 {error:.2f}")
        if episodes is not None:
            said.append(f"formed {episodes:.0f} " + ("time" if episodes == 1 else "times"))
        bars.append({"label": label, "value": occupancy, "error": error,
                     # Pale where the error is withheld, as the written
                     # figure draws it: a missing error bar reads as a small
                     # one, and these are withheld, not small.
                     "hollow": not well, "pale": error is None,
                     "entity": entity, "said": said})
    thin = sum(1 for b in bars if b["hollow"])
    bare = sum(1 for b in bars if b["pale"])
    both = sum(1 for b in bars if b["hollow"] and b["pale"])
    notes = []
    if not bars:
        notes.append("No interactions found.")
    if thin or bare:
        from fastmdxplora.analysis.interaction_summary import bar_notes

        # The same words as the written figure, from one place.
        notes += [note if note.endswith(".") else note + "." for note in
                  bar_notes(thin, bare, both, mark="dashed")]
    if len(rows) > MOST_BARS:
        notes.append(f"The {MOST_BARS} present most often of {len(rows)}.")
    return {"kind": "hbars", "title": "Protein-ligand interactions by type",
            "x_label": "Fraction of frames present", "x_low": 0.0, "x_high": 1.0,
            "bars": bars, "note": " ".join(notes)}


def _residue_entities(root: Path, labels: list[str]) -> list[dict[str, Any] | None]:
    """Resolve saved residue labels only when the analyzed topology makes
    each label unique. An ambiguous or unavailable label remains value-only.
    The structure is found as a series chart's is (`series.topology_held`):
    in a read held to the study, one linked out of it or named outside it
    is refused and named, never opened where it leads."""
    if not labels:
        return []
    from fastmdxplora.gui.series import topology_held

    path = topology_held(root)
    if path is None:
        return [None] * len(labels)
    try:
        from fastmdxplora.analysis.residues import (
            chain_name,
            insertion_code,
            named,
            number,
            remember_insertion_codes,
            several_chains,
        )
        from fastmdxplora.utils.native_output import topology_quietly

        remember_insertion_codes(path)
        topology = topology_quietly(path)
        qualified = several_chains(topology)
        by_label: dict[str, dict[str, Any] | None] = {}
        for residue in topology.residues:
            label = named(residue, qualified=qualified)
            entity = {"kind": "residue", "chain": chain_name(residue),
                      "resi": number(residue), "icode": insertion_code(residue),
                      "resn": str(residue.name)}
            by_label[label] = entity if label not in by_label else None
        return [by_label.get(label) for label in labels]
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return [None] * len(labels)


# ---------------------------------------------------------------------------
# The principal moments of inertia over time
# ---------------------------------------------------------------------------

def _moments(root: Path) -> dict[str, Any] | None:
    """I1 <= I2 <= I3 of each frame analysed, in amu nm², over time."""
    path = root / "analysis" / "moments_of_inertia" / "moments_of_inertia.dat"
    if not _records.is_file(path):
        return None
    rows = []
    with _records.open_text(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#") or not line.strip():
                continue
            values = [_number(v) for v in line.split()]
            if len(values) >= 3:
                rows.append(values[:3])
    if not rows:
        return None
    keep = _thinned(len(rows), MOST_POINTS)
    frames, x, x_label = _clock(root, keep)
    return {
        "kind": "lines", "title": "Principal moments of inertia",
        "x": x, "frames": frames, "x_label": x_label,
        "y_label": "Moment of inertia (amu nm²)", "unit": "amu nm²",
        "series": [{"label": name, "y": [rows[i][k] for i in keep]}
                   for k, name in enumerate(("I₁", "I₂", "I₃"))],
        "thinned": keep[1] - keep[0] if len(keep) > 1 and keep[1] - keep[0] > 1 else None,
        "linked": _linked(root),
    }
