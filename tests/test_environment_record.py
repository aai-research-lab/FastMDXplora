"""The manifest has to say which stack produced the numbers.

Written after a discrepancy that could be demonstrated and not explained:
the 3PTB benchmark's interaction table held 292 pair rows from the release
container and 73 when the same trajectory was re-analysed elsewhere, with
identical settings and identical ligand chemistry, and with the
container's own commit giving the second answer. Everything needed to
localise it was recorded except the one thing that decided it.
"""

from __future__ import annotations

import pytest

from fastmdxplora.provenance import (
    RESULT_BEARING_PACKAGES,
    environment_record,
)


class TestWhatIsRecorded:
    def test_the_packages_that_decide_a_number_are_covered(self):
        """Not every dependency: the ones that change a result.

        mdtraj measures the contacts, RDKit perceives the chemistry,
        OpenMM integrates. A version change in any of them can move a
        reported number without moving a line of this project's code.
        """
        for package in ("mdtraj", "openmm", "rdkit", "numpy"):
            assert package in RESULT_BEARING_PACKAGES

    def test_loaded_packages_report_their_version(self):
        import mdtraj  # noqa: F401
        import numpy  # noqa: F401

        record = environment_record()
        assert record["mdtraj"] and record["mdtraj"] != "loaded"
        assert record["numpy"]

    def test_the_interpreter_and_platform_are_there(self):
        record = environment_record()
        assert record["python"].count(".") == 2
        assert record["platform"]

    def test_an_absent_package_is_none_rather_than_missing(self):
        """"This run did not use RDKit" and "this manifest forgot to say"
        are different statements, and a reader cannot tell them apart if
        the key is simply absent."""
        record = environment_record()
        for package in RESULT_BEARING_PACKAGES:
            assert package in record, f"{package} is not reported at all"

    def test_it_reads_what_ran_not_what_could_run(self, monkeypatch):
        """A subprocess probe answers a different question.

        What could be imported is a fact about the machine; what was
        imported is a fact about the run, and only the second explains a
        number.
        """
        import sys

        monkeypatch.setitem(sys.modules, "propka", None)
        assert environment_record()["propka"] is None


class TestItReachesTheManifest:
    def test_the_orchestrator_writes_it(self):
        import inspect
        from pathlib import Path

        from fastmdxplora import orchestrator

        source = Path(inspect.getfile(orchestrator)).read_text(
            encoding="utf-8")
        writer = source[source.index("def _write_manifest"):]
        writer = writer[:writer.index("\n    def ", 1)]

        assert "environment_record()" in writer, (
            "the manifest records the software version and must record the "
            "stack underneath it")
        assert '"environment"' in writer


class TestTheMetadataFallback:
    """Some packages carry no version attribute at all.

    PDBFixer is one, and it decides every protonation state in a run. The
    installed distribution knows even where the module is silent, so the
    record asks it rather than settling for "loaded".
    """

    def test_a_module_without_an_attribute_is_named_anyway(self, monkeypatch):
        import sys
        import types

        # A module that is loaded, carries no `__version__`, and whose
        # distribution is installed: exactly PDBFixer's shape.
        stand_in = types.ModuleType("scipy")
        monkeypatch.setitem(sys.modules, "scipy", stand_in)

        record = environment_record()
        assert record["scipy"] not in (None, "loaded"), (
            "the distribution's metadata should have supplied a version "
            "where the module did not")

    @pytest.mark.parametrize("name, distribution", [
        ("sklearn", "scikit-learn"), ("openff.toolkit", "openff-toolkit"),
        ("openmmplumed", "openmmplumed"), ("propka", "propka")])
    def test_the_distribution_is_asked_by_its_own_name(self, monkeypatch, name,
                                                       distribution):
        """scikit-learn is imported as sklearn, and the OpenFF toolkit from
        a namespace; asked for by those names, neither is found."""
        import importlib.metadata as metadata
        import sys
        import types

        def version(asked):
            if asked != distribution:
                raise metadata.PackageNotFoundError(asked)
            return "7.8.9"

        monkeypatch.setattr(metadata, "version", version)
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
        assert environment_record()[name] == "7.8.9"

    def test_a_report_with_no_record_names_pdbfixer_too(self):
        """It has no `__version__`, so the list left it out."""
        pytest.importorskip("pdbfixer")
        from importlib.metadata import version

        from fastmdxplora.report.document import _software_versions

        assert _software_versions()["PDBFixer"] == version("pdbfixer")


class TestPropkaIsNamedWhereItRan:
    def test_none_until_setup_reaches_for_it_and_its_version_after(self):
        """In a process of its own: another test may have loaded it here."""
        import json
        import subprocess
        import sys

        pytest.importorskip("propka")
        from importlib.metadata import version

        done = subprocess.run([sys.executable, "-c", (
            "import json\n"
            "from fastmdxplora.provenance import environment_record\n"
            "from fastmdxplora.setup import protonation\n"
            "before = environment_record()['propka']\n"
            "protonation._propka()\n"
            "print(json.dumps([before, environment_record()['propka']]))\n")],
            capture_output=True, text=True, check=True, timeout=300)
        assert json.loads(done.stdout.splitlines()[-1]) == [None, version("propka")]

    def test_loaded_but_unknown_is_still_distinguishable(self, monkeypatch):
        """A module with neither attribute nor installed distribution.

        "Loaded, version unknown" and "not loaded" say different things
        about a run, so they must not collapse onto each other.
        """
        import sys
        import types

        from fastmdxplora import provenance

        # A name with no attribute and no installed distribution. Chosen
        # rather than borrowed: the first draft used propka, which is
        # installed here, so the fallback found 3.5.1 and the test was
        # asserting the opposite of what it meant.
        monkeypatch.setattr(
            provenance, "RESULT_BEARING_PACKAGES",
            ("fastmdx_not_a_real_package", "openmmplumed"))
        monkeypatch.setitem(
            sys.modules, "fastmdx_not_a_real_package",
            types.ModuleType("fastmdx_not_a_real_package"))
        record = provenance.environment_record()

        assert record["fastmdx_not_a_real_package"] == "loaded"
        assert record["openmmplumed"] is None
