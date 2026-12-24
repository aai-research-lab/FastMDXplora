"""The standalone dashboard, and the bundle's copy of it, as the run ended.

``dashboard.html`` is written by the report phase, before the run has ended:
its manifest is not written yet and its live record says it runs. Left so,
the page of every finished study said "Running", and so did the one in
``project_bundle.zip``. Once a run's records say how it ended, the page is
written again from them.
"""

from __future__ import annotations

import contextlib
import html
import json
import re
import zipfile
from pathlib import Path
from types import SimpleNamespace

from fastmdxplora.utils.logging import get_logger

logger = get_logger("gui.dashboard_ended")

#: The records the page reads how the run ended from, its later pieces' too.
_HOW_IT_ENDED = ("manifest.json", "simulation/live_status.json", "stopping.json",
                 "segment-*/manifest.json", "segment-*/simulation/live_status.json")
_PAGE = "report/dashboard.html"

#: When each page and record was last written, by path.
AsTheyStood = dict[Path, int]


def as_they_stand(study: str | Path) -> AsTheyStood:
    """The pages and records of the study at ``study`` and of its runs as
    they are before something is done to it (`say_how_it_ended`). One not to
    be read here stops nothing: its page is left alone too."""
    stood: AsTheyStood = {}
    for one in _it_and_its_runs(Path(study)):
        with contextlib.suppress(OSError):
            stood.update({path: path.stat().st_mtime_ns for path in _records(one)})
    return stood


def _it_and_its_runs(root: Path) -> list[Path]:
    """Never a run that is a link: what it leads to is another study's."""
    runs = root / "runs"
    try:
        if runs.is_symlink() or not runs.is_dir():
            return [root]
        return [root, *(one for one in sorted(runs.iterdir())
                        if one.is_dir() and not one.is_symlink())]
    except OSError:
        return [root]


def _records(root: Path) -> list[Path]:
    return [path for name in (_PAGE, *_HOW_IT_ENDED) for path in root.glob(name)
            if path.is_file()]


def say_how_it_ended(study: str | Path, was: AsTheyStood | None = None, *,
                     carried_on: bool = False) -> bool:
    """The page of the study at ``study``, and of each of its runs, written
    again as its records now say it ended.

    ``was`` (`as_they_stand`): only one of which something was written since,
    and is newer than its page, so a command that did nothing to the study
    leaves its pages alone. ``carried_on``: whatever was written since, the
    page last too: it was written while the study was still being carried on.
    Quietly: a page not written again is no reason to fail a study that has
    ended. Whether any was, and its bundle with it. A stop meanwhile waits
    (`runner.writing_how_it_ended`)."""
    from fastmdxplora.simulation.runner import writing_how_it_ended

    with writing_how_it_ended():
        return _say_how_it_ended(Path(study), was, carried_on)


def _say_how_it_ended(study: Path, was: AsTheyStood | None, carried_on: bool) -> bool:
    written = False
    for one in _it_and_its_runs(study) if was is not None else [study]:
        try:
            page = one / _PAGE
            if any(path.is_symlink() for path in (page, page.parent)) or not page.is_file():
                continue
            if was is not None:
                now = {path: path.stat().st_mtime_ns for path in _records(one)}
                if all(was.get(path) == when for path, when in now.items()):
                    continue
                if not carried_on and max(when for path, when in now.items()
                                          if path != page) < now[page]:
                    continue
            _write_again(one, page)
            written = True
        except Exception as exc:  # noqa: BLE001 - a page, never the outcome
            logger.warning("The dashboard of %s was not written as it ended: %s", one.name, exc)
    return written


def _write_again(root: Path, page: Path) -> None:
    from fastmdxplora.gui.report_dashboard import build_dashboard
    from fastmdxplora.report.bundle import refresh_bundle

    # As the report phase was asked for it: by what it left beside it.
    titled = re.search(r"<title>(.*?) - FastMDXplora</title>",
                       page.read_text(encoding="utf-8"), re.S)
    bundle = page.with_name("project_bundle.zip")
    build_dashboard(
        orchestrator=SimpleNamespace(output_dir=root, system=root.name),
        output_dir=page.parent,
        title=html.unescape(titled.group(1)) if titled else f"FastMDXplora Study: {root.name}",
        include_bundle_link=bundle.is_file(),
        not_produced=_not_produced(page.with_name("not_produced.json")),
    )
    try:
        refresh_bundle(root)
    except (OSError, zipfile.BadZipFile) as exc:
        logger.warning("Could not add the run record to the bundle: %s", exc)


def _not_produced(path: Path) -> list[tuple[str, str]]:
    try:
        return [(str(one["artifact"]), str(one.get("reason") or ""))
                for one in json.loads(path.read_text(encoding="utf-8"))]
    except (OSError, ValueError, KeyError, TypeError):
        return []
