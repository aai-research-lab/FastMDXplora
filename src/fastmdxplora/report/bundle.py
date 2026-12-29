"""Project bundle: the study's results and records in one zip.

Produces a single ``project_bundle.zip`` containing every artifact written
during the run: setup, simulation, analysis and report, without the
Viewer's and the live view's scratch (`fastmdxplora.study_files`). It is a
copy of the study; one made to be sent, and opened by another FastMDXplora,
is `fastmdx report --share`.

It may be sent all the same, so what a shared study never holds it does not
either, by the same list (`sharing.pack.never_shared`): the Agent's
conversations, tags and notes, the record of the process that ran the study.
And its text says the study's folder, home folders and the computer's name
as a shared study's does (`text_scrubbed`, `document_scrubbed`).

It holds results and records, not working matrices (:func:`left_out`): the
clustering's whole frame-by-frame matrix, and any matrix the analyses saved
past :data:`MOST_MATRIX_BYTES`, stay in the study's folder, and
``left_out_of_bundle.txt`` inside the bundle lists each with where it is. A
chignolin study's bundle was 7.3 GB, most of it two copies of one matrix
the dendrogram never needed. The report says the same list where it names
the bundle.

What the study writes as it ends, after this (:data:`WRITTEN_AS_IT_ENDS`: its
manifest, its config, its dashboard), is put in once it has
(:func:`refresh_bundle`). Until it was, the archive went out with thirteen
megabytes of results and no record of what produced them, or an earlier one.
"""

from __future__ import annotations

from fastmdxplora.replaced import PREVIOUS
from fastmdxplora.study_files import is_scratch
from fastmdxplora.utils.logging import get_logger
import copy
import os
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastmdxplora.orchestrator import FastMDXplora
    from fastmdxplora.sharing.pack import _Scrubber

logger = get_logger("report.bundle")


# Paths inside the project root that should be excluded from the bundle
# The study's carrying-on lock (simulation/resume.py) is held while the
# report is made; on Windows a locked file cannot be read, even here.
EXCLUDE_NAMES: frozenset[str] = frozenset(
    {"project_bundle.zip", "fastmdxplora.log", ".DS_Store", ".fastmdxplora-carrying-on"}
)
EXCLUDE_DIR_NAMES: frozenset[str] = frozenset(
    {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache", ".ipynb_checkpoints"}
)
EXCLUDE_SUFFIXES: tuple[str, ...] = (
    ".pyc",
    ".pyo",
    ".tmp",
    ".temp",
    ".part",
    ".swp",
    "~",
)


#: Past this, a matrix the analyses saved (``.npy``, ``.npz``) is a working
#: file the bundle leaves in the study's folder, and says so. 100 MB: the
#: clustering's own map is at most about 4 MB now, and its whole matrix was
#: 3.3 GB for 31,000 frames in a study clustered before.
MOST_MATRIX_BYTES = 100 * 10**6

#: The clustering's whole frame-by-frame matrix: written only when asked
#: (``save_full_matrix``), or by a study clustered before, and left out
#: whatever its size.
WORKING_MATRICES = frozenset({"cluster_rmsd_matrix_full.npy",
                              "hierarchical_distance_matrix.npy"})

#: The list of what was left out, written inside the bundle.
LEFT_OUT_LIST = "left_out_of_bundle.txt"


def left_out(rel: str, size: int) -> str | None:
    """Why the study's file at ``rel`` (``size`` bytes) is left out of the
    bundle, or None where it goes in."""
    path = PurePosixPath(rel)
    if "analysis" not in path.parts[:-1]:
        return None
    if path.name in WORKING_MATRICES:
        return "the clustering's whole frame-by-frame matrix, a working file"
    if path.suffix.lower() in (".npy", ".npz") and size > MOST_MATRIX_BYTES:
        return (f"a matrix the analyses saved, past the bundle's bound of "
                f"{size_said(MOST_MATRIX_BYTES)}")
    return None


def size_said(n_bytes: int) -> str:
    """Bytes as a person reads them: 7.7 GB, 98 MB, 512 KB."""
    for unit, scale in (("GB", 10**9), ("MB", 10**6), ("KB", 10**3)):
        if n_bytes >= scale:
            value = n_bytes / scale
            return f"{value:.1f} {unit}" if value < 10 else f"{value:.0f} {unit}"
    return f"{n_bytes} bytes"


def left_out_of_bundle(root: Path) -> list[tuple[str, int, str]]:
    """What a bundle of the study at ``root`` leaves out: each file's path in
    the study's folder, its size and why, in path order. Read by the bundle
    and by the report, so the two give one list."""
    bundle_path = root / "report" / "project_bundle.zip"
    return _split(root, bundle_path)[1]


def _split(root: Path, bundle_path: Path) -> tuple[list[Path], list[tuple[str, int, str]]]:
    files: list[Path] = []
    left: list[tuple[str, int, str]] = []
    for path in _iter_project_files(root, bundle_path):
        rel = path.relative_to(root).as_posix()
        size = path.stat().st_size
        why = left_out(rel, size)
        if why is None:
            files.append(path)
        else:
            left.append((rel, size, why))
    return files, sorted(left)


#: What a study writes as it ends, once the bundle is made: put last in it,
#: and put in again as the study leaves it (`refresh_bundle`).
WRITTEN_AS_IT_ENDS = ("resolved_config.yml", "simulation/live_status.json",
                      "simulation/live_events.log", "report/not_produced.json",
                      "stopping.json", "report/dashboard.html", "manifest.json")


#: The archive's comment, by which one made since is told from an earlier
#: version's, which held the Agent's conversations, tags and notes.
NAMES_NOBODY = b"FastMDXplora project bundle, 2"


#: Why a prepared system's file is left out.
NAMES_A_FOLDER = "it names a folder of this computer, and is of use only as it is"


#: Up to this, a bundle is refreshed in a copy and put in its place, so one
#: killed meanwhile is left as it was. Past it a copy takes the disk and the
#: time of the trajectory again, and its end is written in place.
MOST_COPIED_BYTES = 10**9


def refresh_bundle(root: Path) -> None:
    """The bundle of the study at ``root``, where it has one, with what the
    study wrote as it ended as it is now. The rest of it is not written
    again: it is the trajectory, and right already."""
    bundle_path = root / "report" / "project_bundle.zip"
    if not bundle_path.is_file() or bundle_path.is_symlink():
        return
    # Another folder's too (`cp -l`): that one's stays as it is.
    shared = bundle_path.stat().st_nlink > 1
    if shared or bundle_path.stat().st_size <= MOST_COPIED_BYTES:
        try:
            _refreshed_in_a_copy(root, bundle_path)
            return
        except OSError:
            # No room for a copy: in place, but never a shared one.
            if shared:
                raise
    _refresh(root, bundle_path)


def _refreshed_in_a_copy(root: Path, bundle_path: Path) -> None:
    from fastmdxplora.record_access import _into_place, _temporary_beside

    descriptor, name = _temporary_beside(bundle_path)
    try:
        with os.fdopen(descriptor, "wb") as copied, bundle_path.open("rb") as made:
            shutil.copyfileobj(made, copied, 1 << 20)
        _refresh(root, Path(name))
        shutil.copymode(bundle_path, name)
        _into_place(name, bundle_path)
    finally:
        Path(name).unlink(missing_ok=True)


def _refresh(root: Path, bundle_path: Path) -> None:
    from fastmdxplora.sharing.pack import never_shared, scrubber_of

    scrub = scrubber_of(root)
    with zipfile.ZipFile(bundle_path) as archive:
        held = archive.infolist()
        made_as = archive.comment
    now = [name for name in WRITTEN_AS_IT_ENDS if (root / name).is_file()]
    old = [one for one in held if one.filename in WRITTEN_AS_IT_ENDS]
    first = min((one.header_offset for one in old), default=None)
    # An earlier version's held what is never shared, and names.
    earlier = made_as != NAMES_NOBODY
    if not earlier and (first is None or all(one.filename in WRITTEN_AS_IT_ENDS for one in held
                            if one.header_offset >= first)):
        # They are its last (`build_bundle`): cut off, and written again.
        with zipfile.ZipFile(bundle_path, "a", zipfile.ZIP_DEFLATED) as archive:
            cut = archive.start_dir if first is None else first
        with bundle_path.open("rb") as made:
            made.seek(cut)
            tail = made.read()
        try:
            with zipfile.ZipFile(bundle_path, "a", zipfile.ZIP_DEFLATED) as archive:
                archive.filelist[:] = [one for one in archive.filelist
                                       if one.filename not in WRITTEN_AS_IT_ENDS]
                archive.NameToInfo = {one.filename: one for one in archive.filelist}
                archive.start_dir = cut
                for name in now:
                    _put(archive, root / name, name, scrub)
        except BaseException:
            # Stopped, or no room left: as it was, a whole archive.
            with bundle_path.open("r+b") as made:
                made.seek(cut)
                made.write(tail)
                made.truncate()
            raise
        return
    # A bundle of an earlier version, which has them among the rest.
    partial = bundle_path.with_name(bundle_path.name + ".part")
    partial.unlink(missing_ok=True)
    try:
        with zipfile.ZipFile(bundle_path) as was, zipfile.ZipFile(
                partial, "x", zipfile.ZIP_DEFLATED) as archive:
            archive.comment = NAMES_NOBODY
            listed, dropped = "", []
            for name, one in {one.filename: one for one in held}.items():
                if never_shared(name):
                    continue
                if name == LEFT_OUT_LIST:
                    listed = was.read(one).decode("utf-8", "replace")
                    continue
                if earlier:
                    done, why = _put_as_it_was(archive, was, one, root, scrub)
                    if why:
                        dropped.append((name, one.file_size, why))
                    if done:
                        continue
                if name not in WRITTEN_AS_IT_ENDS:
                    to = copy.copy(one)
                    # Its size past 4 GB as recorded there: written anew,
                    # and given twice `unzip` refused the archive.
                    to.extra = b""
                    with was.open(name) as source, archive.open(
                            to, "w", force_zip64=True) as sink:
                        shutil.copyfileobj(source, sink, 1 << 20)
            if listed or dropped:
                archive.writestr(LEFT_OUT_LIST, left_out_said(dropped, listed))
            for name in now:
                _put(archive, root / name, name, scrub)
        partial.replace(bundle_path)
    finally:
        partial.unlink(missing_ok=True)


def _put_as_it_was(archive: zipfile.ZipFile, was: zipfile.ZipFile, one: zipfile.ZipInfo,
                   root: Path, scrub: "_Scrubber") -> tuple[bool, str | None]:
    """A text or a document of an earlier version's bundle written into the
    one made of it, as it was but for its paths and names: whether that is
    done (not for what goes in as it was), and why it was left out. A document
    no longer the study's own cannot be made again, and is left out."""
    from fastmdxplora.sharing.pack import _AS_THEY_ARE, _NOT_TEXT, text_of, text_scrubbed

    name = one.filename
    path = PurePosixPath(name)
    if name in WRITTEN_AS_IT_ENDS:
        return False, None
    if name in ("report/report.pdf", "report/slides.pptx"):
        now = root / name
        if now.is_file() and now.read_bytes() == was.read(one):
            return True, _put(archive, now, name, scrub)
        logger.warning("bundle: %s is left out: it is not the one in the study now", name)
        return True, "it is of an earlier report, and may name this computer's folders"
    held = (None if path.suffix.lower() in _NOT_TEXT
            else text_of(name, root / name, scrub, raw=was.read(one)))
    if held is None:
        return False, None
    if path.name in _AS_THEY_ARE:
        named = scrub.left(held[0], hosts=False)
        return bool(named), NAMES_A_FOLDER if named else None
    text, used, _ = text_scrubbed(name, held[0], scrub)
    if not used:
        return False, None
    to = zipfile.ZipInfo(name, one.date_time)
    to.external_attr = one.external_attr
    to.compress_type = zipfile.ZIP_DEFLATED
    archive.writestr(to, text.encode(held[1]))
    return True, None


def _put(archive: zipfile.ZipFile, path: Path, name: str, scrub: "_Scrubber") -> str | None:
    """Write the study's file at ``path`` into the bundle as ``name``, its
    paths and names said as a shared study says them; why it was left out,
    where they cannot be."""
    from fastmdxplora.sharing import ShareRefused
    from fastmdxplora.sharing.pack import (
        _AS_THEY_ARE,
        UNSCRUBBED_DOCUMENT,
        document_scrubbed,
        text_of,
        text_scrubbed,
    )

    body: bytes | None = None
    held = text_of(name, path, scrub)
    if path.name in _AS_THEY_ARE:
        # A run finds its system by its content: whole, or not at all.
        if held is not None and scrub.left(held[0], hosts=False):
            return NAMES_A_FOLDER
    elif held is not None:
        text, used, _ = text_scrubbed(name, held[0], scrub)
        if used:
            body = text.encode(held[1])
    else:
        try:
            body = document_scrubbed(name, path, scrub)
        except ShareRefused as exc:
            logger.warning("bundle: %s is left out: %s (%s)", name, UNSCRUBBED_DOCUMENT, exc)
            return UNSCRUBBED_DOCUMENT
    if body is None:
        archive.write(path, arcname=name)
    else:
        info = zipfile.ZipInfo.from_file(path, name)
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, body)
    return None


def left_out_said(left: list[tuple[str, int, str]], before: str = "") -> str:
    """The list written inside the bundle; ``before`` is one it held already."""
    lines = ["These files of the study were left out of this bundle. Its results and "
             "records do not need them; each is in the study's folder at the path given.", ""]
    lines += [f"{rel}\t{size_said(size)}\t{why}" for rel, size, why in left]
    if before:
        lines = [before.rstrip("\n"), *lines[2:]]
    return "\n".join(lines) + "\n"


def _iter_project_files(root: Path, bundle_path: Path) -> list[Path]:
    """Walk the project tree, excluding the bundle itself, the live log and
    what is never shared."""
    from fastmdxplora.sharing.pack import never_shared

    files: list[Path] = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.resolve() == bundle_path.resolve():
            continue
        if p.name in EXCLUDE_NAMES:
            continue
        rel = p.relative_to(root)
        if any(part in EXCLUDE_DIR_NAMES for part in rel.parts[:-1]):
            continue
        if never_shared(rel.as_posix()):
            continue
        # What a phase run again replaced (`fastmdxplora.replaced`): kept in
        # the study's folder, not in the archive of what the report describes.
        # Nor the windows a study of windows ran again, nor a data deposit,
        # itself an archive of the study.
        if rel.parts[0] in (PREVIOUS, "superseded", "deposit"):
            continue
        # The Viewer's and the live view's scratch, written again when
        # needed: trypsin's bundle carried the 200 snapshots the live view
        # keeps, 52 MB of PDB beside a 7.8 MB trajectory.
        if is_scratch(rel.as_posix()):
            continue
        if p.name.endswith(EXCLUDE_SUFFIXES):
            continue
        files.append(p)
    return files


def build_bundle(
    *,
    orchestrator: "FastMDXplora",
    output_dir: Path,
) -> list[str]:
    """Zip the project tree.

    The archive is written inside the report directory (so a re-run that
    skips the report phase doesn't leave a stale bundle in the project
    root). Paths inside the archive are relative to the project root.
    """
    project_root = orchestrator.output_dir
    bundle_path = output_dir / "project_bundle.zip"

    from fastmdxplora.sharing.pack import scrubber_of

    scrub = scrubber_of(project_root)
    files, left = _split(project_root, bundle_path)
    # What the study writes again as it ends is last (`refresh_bundle`).
    files.sort(key=lambda path: path.relative_to(project_root).as_posix() in WRITTEN_AS_IT_ENDS)

    with zipfile.ZipFile(
        bundle_path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
    ) as zf:
        zf.comment = NAMES_NOBODY
        for f in files:
            arcname = f.relative_to(project_root).as_posix()
            if arcname in WRITTEN_AS_IT_ENDS:
                break
            why = _put(zf, f, arcname, scrub)
            if why:
                left.append((arcname, f.stat().st_size, why))
        if left:
            zf.writestr(LEFT_OUT_LIST, left_out_said(sorted(left)))
        for f in files:
            arcname = f.relative_to(project_root).as_posix()
            if arcname in WRITTEN_AS_IT_ENDS:
                _put(zf, f, arcname, scrub)

    if left:
        logger.info("bundle: left out %d file(s), %s, listed in %s inside it",
                    len(left), size_said(sum(size for _, size, _ in left)), LEFT_OUT_LIST)
    logger.debug("bundle: wrote %s (%d files)", bundle_path, len(files))
    return ["project_bundle.zip"]
