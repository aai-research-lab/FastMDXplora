"""The report as a PDF, from the Markdown it already writes.

The document is the thing somebody reads and sends on, and a Markdown file is
neither. It renders differently in every viewer, it cannot be printed with the
figures where the text put them, and attaching one to an email invites the
question of what to open it with.

This converts ``report.md`` rather than the browser dashboard: the dashboard is
a thing to click through, and a PDF of it would be a picture of an interface.
The report is a document, and a document is what a PDF should be.

WeasyPrint does the rendering. It is the actively maintained option --
wkhtmltopdf has been archived since 2023 -- it implements CSS paged media, so
page breaks and figure placement follow rules rather than luck, and it needs
no browser. It does need Pango and Cairo as system libraries, which is the
cost, and why this is an optional extra rather than a requirement: a report in
four formats should not fail because a fifth could not be produced.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from fastmdxplora.refusals import CodedError

__all__ = ["render_pdf", "PdfUnavailable", "STYLESHEET"]


class PdfUnavailable(CodedError, RuntimeError):
    """Raised when the PDF cannot be produced, saying what would fix it."""

    default_code = "report.format.unavailable"


#: Print styling. Deliberately plain: a report is read for its numbers, and a
#: PDF that looks designed invites the reader to trust the design.
STYLESHEET = """
@page {
    size: A4;
    margin: 2cm 2cm 2.2cm;
    @bottom-center {
        content: counter(page) " of " counter(pages);
        font-family: sans-serif;
        font-size: 8pt;
        color: #666;
    }
}
body {
    font-family: "DejaVu Serif", Georgia, serif;
    font-size: 10.5pt;
    line-height: 1.45;
    color: #1a1a1a;
}
h1 { font-size: 20pt; margin-bottom: 0.2em; }
/* A section should not start at the foot of a page with one line under it. */
h2 { font-size: 14pt; margin-top: 1.4em; break-after: avoid; }
h3 { font-size: 11.5pt; margin-top: 1.1em; break-after: avoid; }
/* Sections numbered, 2 and 2.1, as the GUI's outline numbers them. */
body { counter-reset: section; }
h2 { counter-increment: section; counter-reset: subsection; }
h3 { counter-increment: subsection; }
h2::before { content: counter(section) "  "; }
h3::before { content: counter(section) "." counter(subsection) "  "; }
p, li { orphans: 3; widows: 3; }
code, pre {
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 9pt;
    background: #f4f4f4;
}
pre { padding: 8px; white-space: pre-wrap; break-inside: avoid; }
/* A figure split across a page break is worse than a gap before it. */
img { max-width: 100%; break-inside: avoid; }
table {
    border-collapse: collapse;
    font-size: 9.5pt;
    margin: 0.8em 0;
    width: 100%;
    break-inside: avoid;
}
th, td { border: 1px solid #ccc; padding: 4px 7px; text-align: left; }
th { background: #f0f0f0; }
blockquote { border-left: 3px solid #ddd; margin-left: 0; padding-left: 1em; }
"""


#: A link to anything but the web, mail or a place in the document.
_LINK_TO_A_FILE = re.compile(r"<a\b[^>]*\shref=(?![\"'](?:https?:|mailto:|#))[^>]*>", re.I)


class _NoMarkdownConverter(PdfUnavailable):
    """The Markdown converter is missing, told apart so that a refusal can
    name it together with anything else that is missing."""


def _markdown_to_html(text: str, title: str) -> str:
    """Markdown to HTML, by whichever converter is present.

    One converter, and it is declared. A second path guarded by a try-import
    and named in no manifest is a dependency nobody knows about until it is
    missing -- which is what the dependency guard exists to catch, and did.
    """
    from html import escape

    from fastmdxplora.report.markdown_html import markdown_as_html

    try:
        body = markdown_as_html(text)
    except ImportError as exc:
        raise _NoMarkdownConverter(
            "Rendering the report as a PDF needs a Markdown converter. "
            "Install the report extra (pip install 'fastmdxplora[pdf]') or "
            "conda install -c conda-forge markdown weasyprint."
        ) from exc

    # Inert: raw HTML is shown as written and a link reaches only the web,
    # mail or the report's own folder, so a name in the report cannot have
    # WeasyPrint fetch or attach a file from this machine.
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{escape(title)}</title></head><body>{body}</body></html>"
    )


def render_pdf(
    markdown_path: str | Path,
    pdf_path: str | Path | None = None,
    *,
    title: str = "FastMDXplora report",
    text: str | None = None,
    within: Path | None = None,
) -> Path:
    """Write ``report.pdf`` beside the Markdown it came from.

    ``text``: the report as it is said to somebody else, in place of what the
    file holds. A link in it to a file of the study is then left as words: in
    a PDF it is the file's whole path on this computer. ``within``: the folder
    its pictures are read from, and nowhere else: not a file elsewhere on this
    computer, nor an address.

    Raises :class:`PdfUnavailable` where the tools are absent, naming what to
    install. The caller decides whether that is fatal; for the report phase it
    is not, because four other formats were produced.
    """
    markdown_path = Path(markdown_path)
    if not markdown_path.is_file():
        raise PdfUnavailable(f"No report to convert at {markdown_path}.", code="analysis.data.absent")

    target = Path(pdf_path) if pdf_path else markdown_path.with_suffix(".pdf")

    # Both converters asked about before refusing, and everything missing
    # named at once. This stopped at the first: somebody without either
    # installed WeasyPrint, ran again, and only then heard about Markdown.
    missing: list[str] = []
    unloadable: OSError | None = None
    try:
        from weasyprint import CSS, HTML
    except ImportError:
        missing.append("WeasyPrint")
    except OSError as exc:
        # WeasyPrint imports but cannot find Pango or Cairo. The message it
        # raises names a shared library, which is not what somebody needs to
        # be told.
        unloadable = exc
    # Asked of the converter rather than of the package, so that whatever
    # converts is what is checked.
    html = None
    try:
        html = _markdown_to_html(
            markdown_path.read_text(encoding="utf-8") if text is None else text, title)
    except _NoMarkdownConverter:
        missing.append("Markdown")
    if missing:
        packages = " ".join(name.lower() for name in missing)
        said = " and ".join(missing)
        which = "which is" if len(missing) == 1 else "which are"
        libraries = (" On pip, WeasyPrint also needs Pango and Cairo as system "
                     "libraries; the conda-forge package brings its own."
                     if "WeasyPrint" in missing else "")
        raise PdfUnavailable(
            f"Rendering the report as a PDF needs {said}, {which} not installed. "
            "Install the report extra (pip install 'fastmdxplora[pdf]') or "
            f"conda install -c conda-forge {packages}.{libraries}"
        )
    if unloadable is not None:
        raise PdfUnavailable(
            "WeasyPrint is installed but its system libraries are not: it "
            "needs Pango, Cairo and GDK-PixBuf. On conda-forge these come "
            "with the package (conda install -c conda-forge weasyprint); on "
            "Debian they are libpango-1.0-0, libcairo2 and "
            f"libgdk-pixbuf-2.0-0. The underlying error was: {unloadable}"
        ) from unloadable

    if text is not None:
        html = _LINK_TO_A_FILE.sub("<a>", html)
    # Resolved against the report's own directory, so the figures it references
    # by relative path are found rather than silently dropped.
    only = {} if within is None else {"url_fetcher": _files_of(Path(within))}
    document = HTML(string=html, base_url=str(markdown_path.parent), **only)
    document.write_pdf(str(target), stylesheets=[CSS(string=STYLESHEET)])
    return target


class _NotInTheStudy(ValueError):
    """Said to WeasyPrint, which leaves the picture out and warns."""


def _files_of(folder: Path) -> Any:
    """What WeasyPrint reads a picture with, held to the files in ``folder``:
    it leaves out, with a warning, one that is refused."""
    from urllib.parse import urlsplit
    from urllib.request import url2pathname

    inside = folder.resolve()

    def held(url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "data" and not (
                parts.scheme == "file"
                and Path(url2pathname(parts.path)).resolve().is_relative_to(inside)):
            raise _NotInTheStudy(f"{url} is not in the study")

    try:
        from weasyprint.urls import URLFetcher
    except ImportError:
        # Before 68 a function, not a class.
        from weasyprint import default_url_fetcher

        def fetch(url: str, *args: Any, **kwargs: Any) -> Any:
            held(url)
            return default_url_fetcher(url, *args, **kwargs)

        return fetch

    class Held(URLFetcher):
        def fetch(self, url: str, headers: Any = None) -> Any:
            held(url)
            return super().fetch(url, headers)

    return Held()


def try_render_pdf(
    markdown_path: str | Path,
    *,
    title: str = "FastMDXplora report",
) -> tuple[Path | None, str | None]:
    """Render if possible; otherwise say why, without failing the run.

    Returns ``(path, None)`` or ``(None, reason)``. A report phase that
    produced a document, a dashboard, slides and a bundle should not be marked
    failed because a fifth format needed a library nobody installed.
    """
    try:
        return render_pdf(markdown_path, title=title), None
    except PdfUnavailable as exc:
        return None, str(exc)
    except Exception as exc:  # noqa: BLE001 - a rendering fault is not fatal
        return None, f"The PDF could not be rendered: {exc}"
