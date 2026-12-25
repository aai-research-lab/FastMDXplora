"""Word wrapping preserves filenames that a user may need to copy."""
from fastmdxplora.utils.presenter import _wrap


def test_an_overlong_filename_stays_on_its_own_line():
    filename = "synthetic_trajectory_with_a_long_name.xtc"
    assert _wrap(f"read {filename} next", 12) == ["read", filename, "next"]


def test_text_that_exactly_fits_stays_together():
    assert _wrap("hello world", 11) == ["hello world"]


def test_whitespace_only_input_has_no_lines():
    assert _wrap(" \t \n ", 12) == []
