"""What a study recorded and its report did not say, or said otherwise.

A reader given only a study's folder found the figures printing errors the
text withheld, no charge, charge model or pose for the ligand, missing atoms
"built" where none were missing, a mean temperature from one row, settings
listed as `None` that setup had worked out, and nothing on the two crystal
waters taken from the calcium's site.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

mdtraj = pytest.importorskip("mdtraj")

ATOM = "{kind:<6}{serial:>5} {name:<4} {res:<3} {chain}{seq:>4}    {x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {el:>2}\n"
HEADER = """\
HEADER    HYDROLASE (SERINE PROTEINASE)           27-SEP-82   3PTB
COMPND    MOL_ID: 1;
COMPND   2 MOLECULE: BETA-TRYPSIN;
COMPND   3 CHAIN: A;
COMPND   4 MOL_ID: 2;
COMPND   5 MOLECULE: SOMETHING ELSE;
COMPND   6 CHAIN: Z;
SOURCE    MOL_ID: 1;
SOURCE   2 ORGANISM_SCIENTIFIC: BOS TAURUS;
REMARK   2 RESOLUTION.    1.70 ANGSTROMS.
"""


def _line(kind, name, res, seq, x, el):
    return ATOM.format(kind=kind, serial=seq, name=name, res=res, chain="A", seq=seq,
                       x=x, y=0.0, z=0.0, el=el)


def _pdb(path, *, waters=(), header=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        header + _line("ATOM", " OE1", "GLU", 70, 2.4, "O")
        + _line("HETATM", "CA", "CA", 480, 0.0, "CA")
        + "".join(_line("HETATM", " O", "HOH", 700 + k, x, "O") for k, x in enumerate(waters)))
    return path


class TestAFigureGivesNoErrorTheTextWithholds:
    def _figure(self, series, record=None):
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        from fastmdxplora.analysis.rmsd import RMSD
        from fastmdxplora.statistics import mean_record

        analysis = RMSD()
        record = record or mean_record(series)
        analysis.findings["mean"] = record
        analysis._x_for_overlay = np.arange(series.size, dtype=float)
        fig, ax = plt.subplots()
        ax.plot(analysis._x_for_overlay, series)
        analysis._mark_what_the_mean_rests_on(ax)
        said = " ".join(t.get_text() for t in ax.get_legend().get_texts())
        bands = len(ax.collections)
        plt.close(fig)
        return record, said, bands

    def test_too_few_independent_samples(self):
        for seed in range(200):
            rng = np.random.default_rng(seed)
            record, said, bands = self._figure(0.1 + 0.01 * rng.normal(size=18))
            if record.get("withheld_code") == "analysis.sampling.too_few_independent" \
                    and np.isfinite(record.get("standard_error", np.nan)):
                break
        else:
            pytest.fail("no such record was made")
        assert "\u00b1" not in said and "too few for an error bar" in said
        assert bands == 0

    def test_a_drifting_mean_is_not_said_short_of_samples(self):
        _, said, _ = self._figure(np.linspace(0, 5, 2000), {
            "mean": 2.5, "standard_error": 0.01, "effective_samples": 300.0, "discard": 0,
            "n_frames": 2000, "not_a_measurement": "It is still moving.",
            "withheld_code": "analysis.sampling.still_drifting"})
        assert "still drifting" in said and "too few" not in said

    def test_a_determined_mean_keeps_its_error(self):
        rng = np.random.default_rng(0)
        record, said, _ = self._figure(1.0 + rng.normal(size=2000) * 0.1)
        assert not record.get("not_a_measurement")
        assert "\u00b1" in said


class TestTheLigandInTheMethods:
    POSE = {"name": "BEN", "copy": 1, "pose": "structure", "net_charge": 1,
            "partial_charges": {"method": "AM1-BCC", "by": "AmberTools"},
            "residue": {"name": "BEN", "chain": "A", "resseq": 1}}

    def _methods(self, tmp_path, poses, name="BEN", **parameters):
        from fastmdxplora.report.methods import methods_paragraphs

        setup = {"parameters": {"ligand": ["x.sdf"], "ligand_name": name, "ph": 7.4,
                                "ligand_net_charge": None, **parameters},
                 "resolved_forcefield": {"xmls": ["a.xml"],
                                         "small_molecule_forcefield": "openff-2.2.1"},
                 "ligand_poses": poses}
        said = methods_paragraphs(tmp_path, setup, {})
        return said if isinstance(said, str) else " ".join(str(p) for p in said)

    def test_its_charge_its_charges_and_its_pose(self, tmp_path):
        said = self._methods(tmp_path, [self.POSE])
        assert ("The ligand BEN was parameterized with openff-2.2.1 at a net charge of +1, "
                "with AM1-BCC partial charges computed by AmberTools.") in said
        assert "BEN started where the structure places it (residue A:1" in said

    def test_a_pose_from_the_file_far_from_the_site(self, tmp_path):
        said = self._methods(tmp_path, [{**self.POSE, "pose": "file", "residue": None,
                                         "from_the_structure_s_residue_nm": 2.24}])
        assert ("BEN started at the coordinates of its supplied file, 2.24 nm from the "
                "centre of the structure's own BEN.") in said

    def test_two_ligands_each_with_its_charge(self, tmp_path):
        said = self._methods(tmp_path, [
            self.POSE, {**self.POSE, "name": "ACT", "net_charge": 0}], name=["BEN", "ACT"])
        assert "BEN (net charge +1) and ACT (net charge 0) were" in said

    def test_an_older_record_says_what_it_can(self, tmp_path):
        said = self._methods(tmp_path, [{"name": "BEN", "pose": "file"}])
        assert "with openff-2.2.1." in said and "AM1-BCC" not in said

    def test_a_stated_charge_is_kept_whatever_the_name_s_case(self, tmp_path):
        said = self._methods(tmp_path, [], name="ben", ligand_net_charge=1)
        assert "at a net charge of +1" in said
        said = self._methods(tmp_path, None, name=["BEN", "BEN"], ligand_net_charge=1)
        assert "at a net charge of +1" in said

    def test_charges_made_differently_are_said_apart(self, tmp_path):
        said = self._methods(tmp_path, [self.POSE, {
            **self.POSE, "name": "ACT", "partial_charges": {"method": "given in the file"}}],
            name=["BEN", "ACT"])
        assert ("with AM1-BCC partial charges computed by AmberTools for BEN and the partial "
                "charges given in the supplied file for ACT.") in said

    @pytest.mark.parametrize("damage", [
        {"_repair_built": {"heavy_atoms": "x"}}, {"_repair_built": {"heavy_atoms": 1, "replaced": 3}},
        {"metal_sites": {"crystal_waters_removed": [{}]}}, {"metal_sites": {"crystal_waters_removed": 3}},
        {"ligand_poses": [{"name": "BEN", "file": {}, "partial_charges": 4, "pose": "structure"}]}])
    def test_a_damaged_record_still_has_its_methods(self, tmp_path, damage):
        assert "Ben" not in self._methods(tmp_path, damage.get("ligand_poses"), **damage)

    @pytest.mark.parametrize("forcefield, own, method", [
        ("openff-2.2.1", None, "AM1-BCC"), ("gaff-2.11", None, "AM1-BCC"),
        ("openff-2.2.1", [0.0, 0.0], "AM1-BCC"),
        ("openff-2.2.1", [0.4, -0.4], "given in the file"),
        # Charges from a neural network, and a force field with its own.
        ("openff-2.3.0", None, None), ("espaloma-0.3.2", None, None)])
    def test_how_the_charges_are_made(self, forcefield, own, method):
        from fastmdxplora.setup.ligand import charges_given

        got = charges_given(SimpleNamespace(partial_charges=own), forcefield)
        assert (got or {}).get("method") == method


class TestWhatWasBuilt:
    def test_nothing_missing_is_not_said_built(self):
        from fastmdxplora.report.methods import _repair_said

        said = _repair_said({"heavy_atoms": 0, "in_residues": 0, "residues": 0}, 7.4)
        assert "No heavy atoms were missing" in said and "built" not in said

    def test_what_was_missing_is_counted(self):
        from fastmdxplora.report.methods import _repair_said

        said = _repair_said({"heavy_atoms": 12, "in_residues": 3, "residues": 5,
                             "replaced": ["MSE A:12 to MET"]}, 7.4)
        assert "five residues absent from the coordinates and 12 heavy atoms missing " \
               "from three residues" in said
        assert "with what each change costs: MSE A:12 to MET" in said

    def test_an_older_record_says_any(self):
        from fastmdxplora.report.methods import _repair_said

        assert _repair_said(None, 7.4).startswith("Any missing heavy atoms were built")

    def test_the_repair_is_counted_from_what_the_fixer_lists(self):
        from fastmdxplora.setup.pdbfix import _what_is_built

        class Residue:
            chain = SimpleNamespace(id="A")

        def residue(number, code=""):
            made = Residue()
            made.id, made.insertionCode = number, code
            return made

        one, two, mse = residue("7"), residue("184", "A"), residue("12")
        fixer = SimpleNamespace(missingAtoms={one: ["CG", "CD"], mse: ["SD"]},
                                missingTerminals={residue("7"): ["OXT"], two: ["OXT"]},
                                missingResidues={(0, 4): ["GLY", "SER"]})
        got = _what_is_built(fixer, [(("A", "12"), "MSE A:12 to MET")], {("A", "12")}, 38)
        # A replaced residue's new atom was not missing from the structure.
        assert got == {"heavy_atoms": 4, "in_residues": 2, "residues": 2,
                       "ends_not_built": 38, "replaced": ["MSE A:12 to MET"]}

    def test_chain_ends_left_unbuilt_are_said(self):
        from fastmdxplora.report.methods import _repair_said

        said = _repair_said({"heavy_atoms": 0, "in_residues": 0, "residues": 0,
                             "ends_not_built": 38}, 7.4)
        assert "At chain ends, 38 residues of the sequence absent from the coordinates were not built." in said


class TestTheCalciumSWaters:
    def test_those_removed_are_counted(self, tmp_path):
        from fastmdxplora.setup.prepare import crystal_waters_removed

        given = _pdb(tmp_path / "input.pdb", waters=(-2.4, -2.5, 9.0))
        assert crystal_waters_removed(given, _pdb(tmp_path / "p.pdb")) == [
            {"metal": "CA A:480", "waters": 2}]
        assert crystal_waters_removed(given, given) == []

    def test_a_solute_in_another_frame_is_not_compared(self, tmp_path):
        from fastmdxplora.setup.prepare import crystal_waters_removed

        given = _pdb(tmp_path / "input.pdb", waters=(-2.4,))
        moved = tmp_path / "p.pdb"
        moved.write_text(_line("HETATM", "CA", "CA", 480, 30.0, "CA"))
        assert crystal_waters_removed(given, moved) == []

    def test_the_header_s_molecules_are_those_simulated(self, tmp_path):
        from fastmdxplora.provenance import header_says

        given = _pdb(tmp_path / "input.pdb", header=HEADER)
        given.write_text(given.read_text() + _line("ATOM", " CA", "GLY", 1, 9, "C")[:21] + "Z"
                         + _line("ATOM", " CA", "GLY", 1, 9, "C")[22:])
        assert len(header_says(given)["molecules"]) == 2
        kept = _pdb(tmp_path / "prepared.pdb")
        assert [m["name"] for m in header_says(given, kept)["molecules"]] == ["BETA-TRYPSIN"]

    def test_the_report_says_it_and_gives_the_advice(self, tmp_path):
        from fastmdxplora.report.document import _methods_section

        (tmp_path / "setup").mkdir()
        _pdb(tmp_path / "setup" / "input.pdb", header=HEADER)
        (tmp_path / "setup" / "setup_parameters.json").write_text(json.dumps({
            "parameters": {"ph": 7.4, "nonbonded_cutoff_nm": None, "ligand_net_charge": None},
            "resolved": {"nonbonded_cutoff_nm": 1.0},
            "ligand_poses": [{"name": "BEN", "file": "ligands/BEN.sdf", "net_charge": 1}],
            "metal_sites": {"said": "CA sits in a protein site; check it, as `setup.keep_water: true` says.",
                            "crystal_waters_removed": [{"metal": "CA A:480", "waters": 2}]}}))
        (tmp_path / "setup" / "ligands").mkdir()
        (tmp_path / "setup" / "ligands" / "BEN.sdf").write_text("x")
        said = _methods_section(tmp_path, SimpleNamespace(
            setup_present=True, simulation_present=False, analysis_present=False))
        assert "was not kept (two at CA A:480)" in said
        assert "### To check in this study\n\nCA sits in a protein site" in said
        assert "as `setup.keep_water: true` says" in said
        # The header's molecule, of the chain that is there alone.
        assert "`BETA-TRYPSIN` from Bos taurus, at 1.70 \u00c5 resolution" in said
        assert "SOMETHING ELSE" not in said
        # What setup worked out, in place of None.
        assert "`1.0`, worked out by setup" in said
        assert "**ligand\\_net\\_charge**: `1`" in said or "**ligand_net_charge**: `1`" in said
        # The inputs, where they are.
        assert "`setup/input.pdb`" in said and "`setup/ligands/BEN.sdf`" in said


class TestTheSimulationSSettings:
    def _listed(self, platform):
        from pathlib import Path

        from fastmdxplora.report.document import _settings_listed

        return "\n".join(_settings_listed({"precision": "mixed"}, Path("/s"),
                                          platform_used=platform))

    def test_a_precision_is_not_said_of_a_platform_without_one(self):
        assert "not applied" in self._listed("CPU")
        for platform in ("CUDA", "OpenCL", None):
            assert "not applied" not in self._listed(platform)

    def test_one_temperature_is_not_a_mean(self):
        import inspect

        from fastmdxplora.report import convergence

        judge = next(f for name, f in inspect.getmembers(convergence, inspect.isfunction)
                     if "target_temperature_K" in inspect.signature(f).parameters
                     and "series" in inspect.signature(f).parameters)
        one = judge({"temperature": np.array([285.7])}, target_temperature_K=300.0)
        said = str(one) if not hasattr(one, "__dict__") else repr(vars(one))
        assert "one is not a mean" in said and "The mean temperature was" not in said
        many = judge({"temperature": np.full(50, 285.7) + np.arange(50) % 2},
                     target_temperature_K=300.0)
        said = str(many) if not hasattr(many, "__dict__") else repr(vars(many))
        assert "The mean temperature was" in said
