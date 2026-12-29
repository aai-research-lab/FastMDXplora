"""What the report's bundle holds of a study's file: its text with the
study's folder, home folders and the computer's name said as placeholders."""

from __future__ import annotations

from pathlib import Path

from fastmdxplora.sharing.pack import scrubber_of, text_scrubbed


def as_bundled(root: Path, name: str) -> bytes:
    text = (root / name).read_bytes().decode("utf-8")
    return text_scrubbed(name, text, scrubber_of(root))[0].encode("utf-8")
