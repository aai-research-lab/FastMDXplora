"""`~/protein.pdb` passed the check before a run and was not found by the run."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fastmdxplora.refusals import MissingPathError
from fastmdxplora.setup import pipeline


def test_setup_reads_a_structure_from_home(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "protein.pdb").write_text("END\n", encoding="utf-8")
    read = []

    def resolve(system, form, where):
        read.append((system, form))
        raise RuntimeError("read")

    monkeypatch.setattr(pipeline, "_resolve_input", resolve)

    def setup(system):
        folder = tmp_path / "study" / "setup"
        folder.mkdir(parents=True, exist_ok=True)
        pipeline.run(orchestrator=SimpleNamespace(system=system, output_dir=tmp_path / "study"),
                     output_dir=folder)

    with pytest.raises(Exception, match="read"):
        setup("~/protein.pdb")
    assert read == [(str(tmp_path / "home" / "protein.pdb"), "pdb_file")]
    with pytest.raises(MissingPathError):
        setup("~/other.pdb")
    # No such person: said as a file that is not there, not a traceback.
    with pytest.raises(MissingPathError):
        setup("~nobody-of-that-name/other.pdb")
