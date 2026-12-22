"""A key, a token or an address as it can be sent, or a refusal that does
not show it.

A secret goes to a service in a request's header, and a header holds one
line of plain characters. One copied with its line's end, or read from a
file that ends in one, made Python's HTTP client refuse the header by
quoting it: the whole key in an error message, and from there in a log or a
record. So each secret passes here before it is saved and before a header
is built from it; and so does an AI server's address, which can hold a
password.
"""

from __future__ import annotations

import re
from typing import Any

from fastmdxplora.refusals import StudyError

__all__ = ["is_a_key", "read_from_its_server", "redacted", "sendable", "shown_address",
           "usable_address"]


def sendable(secret: object, *, named: str, then: str = "") -> str:
    """``secret`` without the spaces and line ends around it, ``""`` for
    nothing else. Refused where it is more than a key or cannot be sent, by
    what is wrong with it and never by the secret: ``named`` ("the key in
    OPENAI_API_KEY") says which, and ``then`` where to give it again."""
    text = str(secret or "").strip()
    wrong = _wrong_with(text)
    if not wrong:
        return text
    raise StudyError(
        f"{named[:1].upper()}{named[1:]} {wrong}. Give only the key itself, whole and on one "
        "line, copied from the page it was made on"
        f"{', and give it again' + then if then else ''}. It is not shown here.",
        code="environment.credentials.malformed")


def _wrong_with(text: str) -> str:
    kinds = sorted({_kind(character) for character in text} - {""})
    if re.match(r"(?i)bearer\s", text):
        return "starts with \"Bearer\", which is added when it is sent"
    # `APIKEY=` with something after it: `=` alone may end a key.
    if re.match(r"(?i)(?:export\s+|set\s+)?(?:[a-z_][a-z0-9_]*_(?:key|token)\s*=|"
                r"(?:[a-z_][a-z0-9_]*)?(?:key|token)\s*=+\s*[^=\s])", text):
        return "starts with a variable's name and ="
    if len(text) > 1 and text[0] in "\"'`" and text[-1] == text[0]:
        return "has quotes around it"
    return f"holds {' and '.join(kinds)}, which a key cannot" if kinds else ""


def _kind(character: str) -> str:
    if character in "\r\n\x0b\x0c\x85\u2028\u2029":
        return "a line break"
    if character == "\t":
        return "a tab"
    if character == " ":
        return "a space"
    if ord(character) < 32 or 127 <= ord(character) < 160:
        return "a control character"
    if ord(character) > 126:
        return "a curly quote, a hidden space or another character of a formatted text"
    return ""


def usable_address(url: object, *, then: str = "") -> str:
    """An AI server's address without the spaces around it, ``""`` for
    none. Refused, saying what an address is and never this one, where
    nothing could be asked at it: Python's client quotes what it cannot
    read of one, a password included."""
    text = str(url or "").strip()
    if not text:
        return ""
    wrong = ""
    whole = re.match(r"(?i)https?://([^/?#]*)", text)
    readable = whole and re.fullmatch(
        r"(?:[^\[\]:@%\\]+|\[[0-9A-Fa-f:.]+\])(?::\d{1,5})?", whole.group(1))
    if "@" in text and not readable:
        wrong = ("holds a name or a password before an @, which cannot be used: leave them "
                 "out, and give the key separately when asked")
    elif not whole:
        wrong = "does not start with http:// or https://"
    elif any(_kind(character) for character in text):
        wrong = "holds a space or another character an address cannot have"
    elif "?" in text or "#" in text:
        wrong = "goes on after a ? or a #: give it only up to there"
    elif not readable or not _a_host(whole.group(1)):
        wrong = "names no server that can be read (a name, or a name:port with the port a number)"
    if not wrong:
        return text
    raise StudyError(
        f"The AI server's address {wrong}.{' Give it again' + then + '.' if then else ''}"
        " An address looks like http://localhost:11434/v1 or "
        "https://api.example.org/v1.", code="environment.model.address")


def _a_host(server: str) -> bool:
    """Whether a server's name can be looked up: no empty part (`a..b`),
    none over 63 characters, which Python's client raises on."""
    name = server.rsplit(":", 1)[0] if not server.startswith("[") else ""
    try:
        name.encode("idna")
    except UnicodeError:
        return False
    return True


def shown_address(url: str) -> str:
    """``url`` as it can be said: as it is where it can be used. One that
    cannot (saved by an earlier version) may hold a password anywhere, so
    nothing of it is shown."""
    try:
        return usable_address(url)
    except StudyError:
        return "(an address that cannot be used)"


def read_from_its_server(request: Any, secret: dict[str, str], *,
                         timeout: float = 30.0) -> bytes:
    """What the server of ``request`` (a `urllib.request.Request`) answers,
    ``secret`` (the headers that hold a key) sent to it and to no other.

    Python's client sends a request's headers on to wherever it is
    redirected, unless they are marked as for here alone. Marked, a key is
    missing where the same server moved the page (a / added at its end), so
    that server is asked once more, there and with the key, by the get the
    client had asked it by."""
    import urllib.error
    import urllib.request

    def ask(asked: Any) -> tuple[bytes, str]:
        for name, value in secret.items():
            asked.add_unredirected_header(name, value)
        with urllib.request.urlopen(asked, timeout=timeout) as answer:
            return answer.read(), str(getattr(answer, "url", None) or url)

    url = request.full_url
    try:
        read, there = ask(request)
    except urllib.error.HTTPError as exc:
        there = str(getattr(exc, "url", None) or url)
        if not secret or there == url or not same_server(url, there):
            raise
        exc.close()
    else:
        if not secret or there == url or not same_server(url, there):
            return read
    return ask(urllib.request.Request(there, headers={
        name: value for name, value in request.headers.items()
        if not name.lower().startswith("content-")}))[0]


def same_server(one: str, other: str) -> bool:
    """Whether two addresses are one server's: scheme, name and port."""
    from urllib.parse import urlsplit

    def server(url: str) -> tuple[Any, ...]:
        parts = urlsplit(url)
        return parts.scheme, parts.hostname, parts.port or {"http": 80, "https": 443}.get(
            parts.scheme)

    try:
        return server(one) == server(other)
    except ValueError:
        return False


_KEY_SHAPED = re.compile(r"\b(?:sk|key|api|pk)[-_][A-Za-z0-9_\-]{12,}")


def is_a_key(name: str, given: str = "") -> bool:
    """Whether what was given as an AI model's name is a key: the one just
    given, one by its whole shape, or one with what is copied beside it
    ("Bearer", a variable's name, quotes). A part shaped so is a name's own
    (`acme/mistral-sk-7b-instruct`)."""
    bare = re.sub(r"(?i)^(?:(?:export|set)\s+)?(?:bearer\s+|[a-z_][a-z0-9_]*\s*=\s*)", "",
                  name.strip()).strip("\"'`,;. ")
    return bool((len(given) >= 16 and given in name) or re.fullmatch(
        r"(?:sk|pk|gsk)[-_][A-Za-z0-9_.\-]{12,}|AIza[A-Za-z0-9_\-]{20,}", bare))


def redacted(detail: str, secrets: Any = ()) -> str:
    """``detail`` with every secret in it replaced: a service that answers a
    bad key by quoting it would otherwise put the key into the error, and
    from there into a log or a page."""
    for secret in secrets:
        secret = str(secret or "")
        if secret.lower().startswith("bearer "):
            secret = secret[7:]
        if len(secret) >= 8:
            detail = detail.replace(secret, "[key]")
    return _KEY_SHAPED.sub("[key]", detail)
