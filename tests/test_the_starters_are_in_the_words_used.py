"""New study's examples say what they do in the words the GUI uses.

"10 ns shows a protein settling" was the one starter with a word the GUI
does not use for a run reaching its state.
"""

from __future__ import annotations

import json


def test_no_starter_says_settling() -> None:
    from fastmdxplora.gui.starters import STARTERS

    said = json.dumps(STARTERS).lower()
    assert "settl" not in said
