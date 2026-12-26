"""A key for each launch of the GUI.

On loopback the GUI answered any process on the machine: another account on
a shared workstation, a login node or a compute node running other people's
jobs could list the person's folders, start runs and use their AI model's
key. A page on another website is refused by the Origin and
``Sec-Fetch-Site`` gate (`server._refused_as_from_elsewhere`); a script or
``curl`` sends neither, so it was answered.

Each launch now makes a key. The address printed when the GUI starts carries
it (``/?key=...``); the first request with it is answered with a redirect to
the same address without it, setting a cookie the browser then sends with
every request. A caller may send the key in the ``X-FastMDX-Key`` header
instead. Anything else is refused. The key is saved, for the person, in a
file only their account can read, removed when the GUI stops; it is never
logged.

The cookie is named for the launch, not the port: over SSH tunnels two GUIs
on two machines can both be port 8765 behind two local ports, and a browser
keeps cookies per host, not per port. It is ``SameSite=Lax`` so a link
followed from a study's own document (served sandboxed, so its origin is
opaque) still carries it; other websites stay refused by the Origin gate.

A hosted GUI (`gui.hosting`) makes no key: the proxy's secret is its trust.
"""

from __future__ import annotations

import atexit
import hashlib
import hmac
import os
import re
import secrets
import socket
import threading
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

__all__ = [
    "KEY_HEADER",
    "REFUSED_HEADER",
    "LaunchKey",
    "address_said",
    "address_said_again",
    "for_port",
    "key_folder",
    "open_in_browser",
    "serving",
    "without_the_key",
]

#: The header a caller other than a browser may send the key in.
KEY_HEADER = "X-FastMDX-Key"

#: On the refusal of a request without the key (`launch-key`): what tells it
#: from a route's own 403.
REFUSED_HEADER = "X-FastMDX-Refused"

#: The query parameter the printed address carries the key in.
KEY_PARAMETER = "key"

#: The pages the key is traded at. Only these: other routes have a ``key``
#: of their own in their query (the Viewer's study beside, the Agent's
#: conversations), which is no launch key.
PAGES = frozenset({"/", "/index", "/results", "/live"})

_COOKIE_PREFIX = "fastmdx_"


def key_folder() -> Path:
    """Where each launch's keyed address is saved: the person's settings
    folder, which ``FASTMDXPLORA_CONFIG_DIR`` moves. Whole, however that is
    given: it is printed, opened as a ``file://`` address, and removed after
    a change of working folder. Not resolved: a folder that is a link is
    refused (`_written_privately`)."""
    from fastmdxplora.user_dir import user_config_dir

    folder = user_config_dir()
    try:
        folder = folder.absolute()
    except OSError:  # The working folder is gone: said where it is written.
        pass
    return folder / "gui-keys"


def _file_stem(port: int) -> str:
    """The name of a launch's files: this machine's and the port. Two nodes
    of a cluster share one home folder and both take 8765: named for the
    port alone, the second launch replaced the first's address, printed
    nowhere else in a job's output."""
    name = socket.gethostname()
    plain = re.sub(r"[^A-Za-z0-9.-]+", "_", name)[:100].strip(".") or "host"
    if plain != name:
        # Two names that differ only in what was changed are told apart.
        digest = hashlib.sha256(name.encode("utf-8", "surrogateescape")).hexdigest()[:8]
        plain = f"{plain}.{digest}"
    return f"{plain}-{int(port)}"


def without_the_key(path: str) -> str:
    """A request's path with any key taken out of its query, for a log line
    or a redirect: the key is never written anywhere but the key file."""
    parts = urlsplit(path)
    if not parts.query:
        return path
    kept = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True)
            if name != KEY_PARAMETER]
    return urlunsplit(parts._replace(query=urlencode(kept)))


def _key_in_query(path: str) -> str | None:
    for name, value in parse_qsl(urlsplit(path).query, keep_blank_values=True):
        if name == KEY_PARAMETER:
            return value
    return None


@dataclass
class LaunchKey:
    """The key of one launch, the cookie that carries it, and its file."""

    key: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    launch_id: str = field(default_factory=lambda: secrets.token_hex(4))
    file: Path | None = None
    opener_file: Path | None = None

    @property
    def cookie_name(self) -> str:
        return f"{_COOKIE_PREFIX}{self.launch_id}"

    def set_cookie(self) -> str:
        """The ``Set-Cookie`` value: only this launch's GUI reads it, it is
        gone when the browser closes (no ``Max-Age`` or ``Expires``), and no
        script on the page can read it."""
        return f"{self.cookie_name}={self.key}; HttpOnly; SameSite=Lax; Path=/"

    def matches(self, given: str | None) -> bool:
        if not given:
            return False
        return hmac.compare_digest(given.encode("utf-8", "replace"), self.key.encode("utf-8"))

    def admits(self, headers: object) -> bool:
        """Whether a request's header or this launch's cookie holds the key.
        ``headers`` is the request's (an ``email.message.Message``)."""
        get = getattr(headers, "get", None)
        if get is None:
            return False
        if self.matches(get(KEY_HEADER)):
            return True
        all_of = getattr(headers, "get_all", None)
        cookies = all_of("Cookie") if all_of is not None else [get("Cookie")]
        for line in cookies or []:
            for part in str(line or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == self.cookie_name and self.matches(value):
                    return True
        return False

    def images_ticket(self, study: object) -> str:
        """What stands in for the cookie when a page of ``study`` shows the
        study's images (`server._send_artifact`): it names no key, is good
        for that study's images alone, and ends with the launch."""
        return hmac.new(self.key.encode("utf-8"), f"images of {study}".encode("utf-8", "replace"),
                        "sha256").hexdigest()[:32]

    def key_asked(self, path: str) -> str | None:
        """The key a page's address carries, if it carries one."""
        if urlsplit(path).path not in PAGES:
            return None
        return _key_in_query(path)

    def keyed(self, url: str) -> str:
        """``url`` with the key in its query: the address to open."""
        parts = urlsplit(url)
        query = parse_qsl(parts.query, keep_blank_values=True)
        query = [(name, value) for name, value in query if name != KEY_PARAMETER]
        query.append((KEY_PARAMETER, self.key))
        return urlunsplit(parts._replace(path=parts.path or "/", query=urlencode(query)))

    def save(self, port: int, keyed_url: str) -> Path | None:
        """Write the keyed address to this machine's key file of ``port``: its folder
        made ``0700``, the file made ``0600`` as it is created (never
        written, then narrowed). A file left by an earlier launch on the
        port is replaced. None where the key folder is not this account's
        alone."""
        self.file = _written_privately(f"{_file_stem(port)}.url", keyed_url + "\n")
        return self.file

    def opener(self, port: int, keyed_url: str) -> Path | None:
        """A page, beside the key file and as private, that takes the
        browser to ``keyed_url``. Opened in place of the address: a browser
        started with the address in its arguments shows the key to every
        account that lists the machine's processes."""
        from html import escape

        target = escape(keyed_url, quote=True)
        page = ("<!doctype html><meta charset=\"utf-8\">"
                "<meta name=\"referrer\" content=\"no-referrer\">"
                f"<meta http-equiv=\"refresh\" content=\"0; url={target}\">"
                "<title>FastMDXplora</title>"
                f"<p><a href=\"{target}\">Open the FastMDXplora GUI</a></p>\n")
        self.opener_file = _written_privately(f"{_file_stem(port)}.html", page)
        return self.opener_file

    def remove(self) -> None:
        """Remove the key file and the opener, if they are still this
        launch's."""
        for name in ("file", "opener_file"):
            path = getattr(self, name)
            setattr(self, name, None)
            if path is None:
                continue
            try:
                if not path.is_file() or path.is_symlink():
                    continue
                if self.key in path.read_text(encoding="utf-8"):
                    path.unlink()
            except OSError:
                pass


def _written_privately(name: str, text: str) -> Path | None:
    """``text`` written to ``name`` in the key folder: the folder ``0700``,
    the file ``0600`` from the moment it exists, any earlier one replaced.
    None, with nothing written, for a folder that is a link, another
    account's, or open to others after narrowing: another account could
    swap what is written there."""
    import stat

    folder = key_folder()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(folder, 0o700, follow_symlinks=False)
    except (OSError, NotImplementedError):
        pass
    seen = os.lstat(folder)
    getuid = getattr(os, "getuid", None)
    if (stat.S_ISLNK(seen.st_mode) or not stat.S_ISDIR(seen.st_mode)
            or (getuid is not None and seen.st_uid != getuid())
            or stat.S_IMODE(seen.st_mode) & 0o077):
        return None
    path = folder / name
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def address_said(bare_url: str, keyed_url: str, key: LaunchKey | None, stream: object) -> str:
    """The address to print as the GUI starts: with the key, to a terminal;
    written to a file (a cluster job's output, often readable by every
    account), the bare address and where the keyed one is saved. Where it
    could not be saved, the keyed one all the same: no one could open the
    GUI without it."""
    if key is None or _to_a_terminal(stream) or key.file is None:
        return keyed_url + _in_place_of_every_address(bare_url)
    return address_said_again(bare_url, key)


def _to_a_terminal(stream: object) -> bool:
    isatty = getattr(stream, "isatty", None)
    return bool(isatty()) if callable(isatty) else False


def _in_place_of_every_address(bare_url: str) -> str:
    """What to open for a GUI bound to every address of its machine, which
    ``0.0.0.0`` names on that machine alone."""
    if urlsplit(bare_url).hostname != "0.0.0.0":
        return ""
    return (" (from another machine, with this machine's name in place of 0.0.0.0; "
            "through a tunnel, with 127.0.0.1)")


def address_said_again(bare_url: str, key: LaunchKey | None) -> str:
    """The address of a GUI said once more, later: the bare one, and where
    the one with the key is. The key is printed once."""
    if key is None:
        return bare_url
    if key.file is None:
        said = f"{bare_url} (open the address printed as it started, which carries its key)"
    else:
        said = f"{bare_url} (open the address saved in {key.file}, which carries its key)"
    return said + _in_place_of_every_address(bare_url)


def _browser_is_elsewhere() -> bool:
    """Whether the browser this session would open runs on another machine,
    or none here has a screen: the page to open is a file on this one. Over
    SSH, unless a display is forwarded and no other browser is named; and in
    a remote editor's terminal (VS Code's), which names a helper of its own
    in ``BROWSER`` that hands the address to the person's machine, over SSH
    or not (a container, a tunnel)."""
    browser = os.environ.get("BROWSER", "")
    if "helpers/browser" in browser.replace("\\", "/"):
        return True
    over_ssh = any(os.environ.get(name) for name in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"))
    return over_ssh and (bool(browser) or not os.environ.get("DISPLAY"))


def open_in_browser(keyed_url: str) -> None:
    """Open ``keyed_url`` in the person's browser through the private
    opener page, never with the key on a command line; best effort, and said
    where it was not opened."""
    import sys
    import webbrowser

    port = urlsplit(keyed_url).port
    key = for_port(port) if port is not None else None
    # In a job's output the address above is the bare one, which is refused.
    address = ("the address printed above"
               if key is None or key.file is None or _to_a_terminal(sys.stdout)
               else f"the address saved in {key.file}")
    if _browser_is_elsewhere():
        bound = urlsplit(keyed_url).hostname or "127.0.0.1"
        # The tunnel's far end is where the GUI listens; its near end is
        # always the person's own machine.
        far = "localhost" if bound in ("127.0.0.1", "localhost", "0.0.0.0") else bound
        instead = ("" if bound in ("127.0.0.1", "localhost")
                   else f", with 127.0.0.1 in place of {bound}")
        print(f"The browser was not opened: this is a remote session. Open {address} on "
              f"your own machine{instead}, with port {port} forwarded to it: ssh -L "
              f"{port}:{far}:{port} {socket.gethostname()} (for a compute node, add -J "
              "and the login node), or your editor's port forwarding.", file=sys.stderr)
        return
    page = None
    if key is not None:
        try:
            page = key.opener(port, keyed_url)
        except OSError:
            page = None
    # Never the key on a command line: without the page, the printed address
    # stands.
    opened = False
    if page is not None:
        try:
            opened = webbrowser.open(page.as_uri(), new=2) is not False
        except (OSError, ValueError, webbrowser.Error):
            opened = False
    if not opened:
        print(f"The browser was not opened: open {address}.", file=sys.stderr)


# The launches this process serves, by port: what a caller in the same
# process (a readiness probe, a test's helper) sends to its own GUI.
_live: dict[int, LaunchKey] = {}
_live_lock = threading.Lock()


def started(port: int, key: LaunchKey) -> None:
    with _live_lock:
        _live[int(port)] = key


def stopped(port: int, key: LaunchKey) -> None:
    with _live_lock:
        if _live.get(int(port)) is key:
            del _live[int(port)]
    key.remove()


def serving() -> bool:
    """Whether this process serves a GUI now, whose address it printed."""
    with _live_lock:
        return bool(_live)


def for_port(port: int) -> LaunchKey | None:
    """The key of the GUI this process serves on ``port``, if it serves one."""
    with _live_lock:
        return _live.get(int(port))


@atexit.register
def _remove_every_key_file() -> None:
    with _live_lock:
        keys = list(_live.values())
    for key in keys:
        key.remove()


def remove_as_the_process_ends() -> None:
    """Every key file removed by a signal's handler, which may have cut in
    where the lock is held: read without it."""
    for key in list(_live.values()):
        key.remove()
