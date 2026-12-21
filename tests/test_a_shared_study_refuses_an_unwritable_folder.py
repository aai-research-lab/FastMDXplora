"""A folder a shared study cannot be written to is refused, by name.

Opening a study into a folder one may not write to, packing it into one,
or saving its share record in a study folder on a read-only disk ended in
a traceback. Each is now refused with `environment.share.unwritable`,
naming the folder; a file that cannot be read elsewhere is still not said
to be a folder that cannot be written.
"""

from __future__ import annotations

import errno
from pathlib import Path

import pytest

from fastmdxplora.refusals import code_for
from fastmdxplora.sharing import ShareRefused


def _denied(path: Path, number: int = errno.EACCES) -> OSError:
    return OSError(number, "Permission denied" if number == errno.EACCES
                   else "Read-only file system", str(path))


def test_the_code_is_registered_with_the_folder_it_names():
    code = code_for("environment.share.unwritable")
    assert code.detail_keys == ("path",)
    assert "cannot be written" in code.summary


def test_opening_into_a_folder_that_cannot_be_made_is_refused(tmp_path, monkeypatch):
    from fastmdxplora.sharing import opening

    locked = tmp_path / "locked"
    locked.mkdir()
    into = locked / "studies" / "opened"
    real = Path.mkdir

    def mkdir(self, *args, **kwargs):
        if locked in self.parents:
            raise _denied(locked / "studies")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    with pytest.raises(ShareRefused) as refused:
        opening.open_shared(str(tmp_path / "study.zip"), into=into)
    assert refused.value.refusal.code == "environment.share.unwritable"
    message = str(refused.value)
    assert f"could not be opened into {locked}: that folder cannot be written" in message
    assert "`--open-into`" in message
    assert refused.value.refusal.details["path"] == str(locked)


@pytest.mark.parametrize("number", [errno.EACCES, errno.EROFS])
def test_a_write_refused_in_the_folder_opened_into_is_said(tmp_path, monkeypatch, number):
    from fastmdxplora.sharing import opening

    into = tmp_path / "into"
    into.mkdir()

    def opened(*args, **kwargs):
        raise _denied(into / ".fastmdx-opening-x" / "archive.zip", number)

    monkeypatch.setattr(opening, "_opened", opened)
    with pytest.raises(ShareRefused) as refused:
        opening.open_shared(str(tmp_path / "study.zip"), into=into)
    assert refused.value.refusal.code == "environment.share.unwritable"
    assert "nothing was opened" in str(refused.value)
    assert refused.value.refusal.details["path"] == str(into)


def test_an_archive_here_that_cannot_be_read_is_not_said_unwritable(tmp_path, monkeypatch):
    from fastmdxplora.sharing import opening

    into = tmp_path / "into"
    into.mkdir()
    archive = tmp_path / "elsewhere" / "study.zip"

    def opened(*args, **kwargs):
        raise _denied(archive)

    monkeypatch.setattr(opening, "_opened", opened)
    with pytest.raises(PermissionError):
        opening.open_shared(str(archive), into=into)


def test_packing_into_a_folder_that_cannot_be_written_is_refused(tmp_path, monkeypatch):
    from fastmdxplora.sharing import pack

    target = tmp_path / "readonly" / "study.zip"
    target.parent.mkdir()

    def packed(*args, **kwargs):
        raise _denied(target.parent / ".study.zip.tmp", errno.EROFS)

    monkeypatch.setattr(pack, "_packed", packed)
    with pytest.raises(ShareRefused) as refused:
        pack.share_study(tmp_path / "study", target)
    assert refused.value.refusal.code == "environment.share.unwritable"
    message = str(refused.value)
    assert f"could not be written to {target.parent}: that folder cannot be written" in message
    assert "nothing was written" in message
    assert refused.value.refusal.details["path"] == str(target.parent)


def test_packing_into_a_missing_folder_under_one_that_cannot_be_written_is_refused(
        tmp_path, monkeypatch):
    """`mkdir` names the highest folder it could not make, above the
    archive's folder."""
    from fastmdxplora.sharing import pack

    locked = tmp_path / "locked"
    locked.mkdir()
    target = locked / "shares" / "new" / "study.zip"

    def packed(*args, **kwargs):
        raise _denied(locked / "shares", errno.EROFS)

    monkeypatch.setattr(pack, "_packed", packed)
    with pytest.raises(ShareRefused) as refused:
        pack.share_study(tmp_path / "study", target)
    assert refused.value.refusal.code == "environment.share.unwritable"
    assert refused.value.refusal.details["path"] == str(locked)


def test_a_folder_named_like_the_archive_s_is_not_taken_for_it(tmp_path, monkeypatch):
    from fastmdxplora.sharing import pack

    target = tmp_path / "out" / "study.zip"
    target.parent.mkdir()

    def packed(*args, **kwargs):
        raise _denied(tmp_path / "out2" / "manifest.json")

    monkeypatch.setattr(pack, "_packed", packed)
    with pytest.raises(PermissionError):
        pack.share_study(tmp_path / "study", target)


def test_a_study_file_that_cannot_be_read_is_not_said_unwritable(tmp_path, monkeypatch):
    from fastmdxplora.sharing import pack

    target = tmp_path / "out" / "study.zip"
    target.parent.mkdir()

    def packed(*args, **kwargs):
        raise _denied(tmp_path / "study" / "report" / "report.md")

    monkeypatch.setattr(pack, "_packed", packed)
    with pytest.raises(PermissionError):
        pack.share_study(tmp_path / "study", target)


def test_a_share_record_that_cannot_be_written_is_refused(tmp_path, monkeypatch):
    from fastmdxplora.sharing import zenodo

    study = tmp_path / "study"
    study.mkdir()
    real = Path.write_text
    real_unlink = Path.unlink

    def write_text(self, *args, **kwargs):
        if self.parent == study:
            raise _denied(self, errno.EROFS)
        return real(self, *args, **kwargs)

    def unlink(self, *args, **kwargs):
        # A read-only disk refuses even taking away a file not there.
        if self.parent == study:
            raise _denied(self, errno.EROFS)
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", write_text)
    monkeypatch.setattr(Path, "unlink", unlink)
    with pytest.raises(ShareRefused) as refused:
        zenodo._keep(study, {"zenodo": {}})
    assert refused.value.refusal.code == "environment.share.unwritable"
    assert refused.value.refusal.details["path"] == str(study / "shared_to.json")
    assert "the study's folder cannot be written" in str(refused.value)
    assert "a draft on Zenodo made for it is found and finished then" in str(refused.value)
    assert not list(study.iterdir())


def test_an_archive_in_a_folder_that_may_not_be_entered_is_said_unreadable(
        tmp_path, monkeypatch):
    """Not a traceback from looking at it, and not a folder that cannot be
    written: the archive cannot be read."""
    from fastmdxplora.sharing import opening

    archive = tmp_path / "closed" / "study.zip"
    into = tmp_path / "into"
    into.mkdir()
    real = Path.stat

    def stat(self, *args, **kwargs):
        if self == archive:
            raise _denied(archive)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)
    with pytest.raises(ShareRefused) as refused:
        opening.open_shared(str(archive), into=into)
    assert refused.value.refusal.code == "environment.share.not_a_study"
    assert f"{archive} could not be read (Permission denied)" in str(refused.value)
    assert "nothing was opened" in str(refused.value)
    assert [p.name for p in into.iterdir()] == []
