"""The analyses read the ligand file setup recorded, and say what it is.

`--ligand hit1.sdf --ligand-name BEN` saved `setup/ligands/hit1.sdf`, the
analyses looked for `BEN*.sdf`, guessed a charge of -1 for +1 and left the
salt bridges out. And any file found there was reported as "resolved during
setup, at the pH simulated", one nobody had checked against the pH included.
"""

from __future__ import annotations

import hashlib
import json

import pytest

md = pytest.importorskip("mdtraj")
pytest.importorskip("rdkit")

from fastmdxplora.analysis.ligand_chemistry import (  # noqa: E402
    deposit_perceived_chemistry,
    resolve_ligand_chemistry,
)

AMIDINIUM = "NC(=[NH2+])c1ccccc1"


def _molecule(smiles=AMIDINIUM):
    from rdkit import Chem
    from rdkit.Chem import AllChem

    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    AllChem.EmbedMolecule(mol, randomSeed=7)
    return mol


def _write(path, mol):
    from rdkit import Chem

    path.parent.mkdir(parents=True, exist_ok=True)
    writer = Chem.SDWriter(str(path))
    writer.write(mol)
    writer.close()


def _trajectory(mol, resname="BEN"):
    topology = md.Topology()
    residue = topology.add_residue(resname, topology.add_chain())
    atoms = [topology.add_atom(f"{a.GetSymbol()}{a.GetIdx()}",
                               md.element.get_by_symbol(a.GetSymbol()), residue)
             for a in mol.GetAtoms()]
    for bond in mol.GetBonds():
        topology.add_bond(atoms[bond.GetBeginAtomIdx()], atoms[bond.GetEndAtomIdx()])
    xyz = mol.GetConformer().GetPositions()[None] / 10.0
    return md.Trajectory(xyz, topology), list(range(mol.GetNumAtoms()))


def _study(root, file="hit1.sdf", name="BEN", mol=None, **record):
    """A study's setup folder as setup leaves it for one ligand file."""
    path = root / "setup" / "ligands" / file
    _write(path, mol if mol is not None else _molecule())
    record.setdefault("ligand_poses", [{
        "name": name, "copy": 1, "file": f"ligands/{file}",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}])
    record.setdefault("parameters", {"ph": 7.4})
    (root / "setup" / "setup_parameters.json").write_text(json.dumps(record))
    return path


def _resolved(root, **more):
    traj, atoms = _trajectory(_molecule())
    return resolve_ligand_chemistry(traj, "BEN", atoms, run_dir=root, **more)


class TestTheRecordedFileIsRead:
    def test_a_file_not_named_after_its_residue(self, tmp_path):
        _study(tmp_path)
        got = _resolved(tmp_path)
        assert got.source == "run"
        assert got.as_record()["formal_charge"] == 1
        assert "hit1.sdf" in got.detail
        assert got.charge_was_ambiguous is False

    def test_from_the_setup_folder_itself(self, tmp_path):
        """A run given `setup_from` hands over that study's setup folder."""
        _study(tmp_path)
        assert _resolved(tmp_path / "setup").source == "run"

    def test_not_another_ligand_s_file(self, tmp_path):
        """The record says which residue each file is; one of the same atoms
        under another name is not taken."""
        _study(tmp_path, name="LIG")
        got = _resolved(tmp_path)
        assert got.source == "perceived"
        assert "no file for BEN" in got.not_used

    def test_not_a_guess_an_earlier_version_left_there(self, tmp_path):
        """2.6.1 guessed -1, saved `BEN.sdf` beside `hit1.sdf`, and would
        read it back as setup's answer."""
        _study(tmp_path)
        wrong = _molecule()
        next(a for a in wrong.GetAtoms() if a.GetFormalCharge()).SetFormalCharge(-1)
        _write(tmp_path / "setup" / "ligands" / "BEN.sdf", wrong)
        got = _resolved(tmp_path)
        assert "hit1.sdf" in got.detail and got.as_record()["formal_charge"] == 1

    def test_a_file_changed_since_is_not_used_and_that_is_said(self, tmp_path):
        from fastmdxplora.report.document import _findings_notes

        path = _study(tmp_path)
        path.write_text(path.read_text() + "\n")
        got = _resolved(tmp_path)
        assert got.source == "perceived"
        assert "changed since" in got.not_used
        notes = " ".join(_findings_notes({"ligand_chemistry": got.as_record()}))
        assert "hit1.sdf has changed since setup used it" in notes

    def test_a_mol2_file_is_said_not_read(self, tmp_path):
        _study(tmp_path, file="hit1.mol2")
        assert "hit1.mol2 is a MOL2 file, which the analyses do not read" in _resolved(
            tmp_path).not_used

    @pytest.mark.parametrize("record", [
        {"ligand_poses": [{"name": "BEN", "file": "ligands/hit\0.sdf"}]},
        {"parameters": {"_ligand_protonation": 7}}])
    def test_a_damaged_record_stops_nothing(self, tmp_path, record):
        _study(tmp_path, **record)
        assert _resolved(tmp_path).source in ("run", "perceived")

    def test_a_study_from_before_the_record_is_searched_by_name(self, tmp_path):
        _study(tmp_path, file="BEN.sdf", ligand_poses=None)
        got = _resolved(tmp_path)
        assert got.source == "run" and got.protonation is None
        assert "pH" not in got.confidence


class TestSeveralLigands:
    def _pair(self, root, first, second, names, files):
        traj = _trajectory(first, names[0])[0].stack(_trajectory(second, names[1])[0])
        poses, copies = [], {}
        for mol, name, file in zip((first, second), names, files):
            path = _study(root, file=file, mol=mol)
            copies[name] = copies.get(name, 0) + 1
            poses.append({"name": name, "copy": copies[name], "file": f"ligands/{file}",
                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        _study(root, file=files[1], mol=second, ligand_poses=poses)
        return resolve_ligand_chemistry(
            traj, " ".join(dict.fromkeys(names)), list(range(traj.n_atoms)), run_dir=root)

    def test_two_ligands_each_from_its_file(self, tmp_path):
        got = self._pair(tmp_path, _molecule(), _molecule("CC(=O)[O-]"),
                         ("BEN", "ACT"), ("hit1.sdf", "hit2.sdf"))
        assert got.source == "run" and "hit1.sdf and hit2.sdf" in got.confidence
        charges = {a.GetIdx(): a.GetFormalCharge() for a in got.mol.GetAtoms()
                   if a.GetFormalCharge()}
        n = _molecule().GetNumAtoms()
        assert sorted(charges.values()) == [-1, 1]
        assert next(i for i, q in charges.items() if q == 1) < n
        assert next(i for i, q in charges.items() if q == -1) >= n

    def test_two_copies_protonated_differently(self, tmp_path):
        got = self._pair(tmp_path, _molecule(), _molecule("NC(=N)c1ccccc1"),
                         ("BEN", "BEN"), ("BEN_A1.sdf", "BEN_B1.sdf"))
        n = _molecule().GetNumAtoms()
        assert got.source == "run"
        assert [a.GetIdx() < n for a in got.mol.GetAtoms() if a.GetFormalCharge()] == [True]


    def test_a_trajectory_of_the_second_copy_alone(self, tmp_path):
        neutral = _molecule("NC(=N)c1ccccc1")
        self._pair(tmp_path, _molecule(), neutral,
                   ("BEN", "BEN"), ("BEN_A1.sdf", "BEN_B1.sdf"))
        traj, atoms = _trajectory(neutral)
        got = resolve_ligand_chemistry(traj, "BEN", atoms, run_dir=tmp_path)
        assert got.source == "run" and got.file == "BEN_B1.sdf"

    def test_one_titrated_and_one_with_nothing_to_titrate(self):
        from fastmdxplora.analysis.ligand_chemistry import _protonated_by

        record = {"parameters": {"_ligand_protonation": [
            {"resname": "BEN", "ph": 7.4, "computed": True},
            {"resname": "BNZ", "ph": 7.4, "computed": False}]}}
        assert _protonated_by(record, "BEN BNZ") == ("setup in part", 7.4)
        assert _protonated_by(record, "BEN") == ("setup", 7.4)


class TestARunWhoseSystemCannotBeConfirmed:
    def test_its_own_setup_is_read_and_nothing_stops(self, tmp_path, monkeypatch):
        """Asking which system was simulated can be refused (it was moved or
        replaced); the analysis went on with the run's own setup."""
        from fastmdxplora.analysis.pl_interactions import ProteinLigandInteractions
        from fastmdxplora.refusals import MissingResultError
        from fastmdxplora.simulation import pipeline

        _study(tmp_path)

        def refused(_run):
            raise MissingResultError("not the one simulated", code="simulation.system.missing")

        monkeypatch.setattr(pipeline, "setup_records_of", refused)
        analysis = ProteinLigandInteractions(
            ligand_resname="BEN", output_dir=tmp_path / "analysis" / "pl")
        assert analysis._setup_it_simulated() is None
        assert _resolved(analysis._run_directory()).source == "run"


class TestAGuessStaysAGuess:
    def test_the_second_analysis_does_not_call_it_setup_s(self, tmp_path):
        traj, atoms = _trajectory(_molecule())
        (tmp_path / "setup" / "ligands").mkdir(parents=True)
        first = resolve_ligand_chemistry(traj, "BEN", atoms, run_dir=tmp_path)
        assert first.source == "perceived"
        assert deposit_perceived_chemistry(first, tmp_path).is_file()
        again = resolve_ligand_chemistry(traj, "BEN", atoms, run_dir=tmp_path)
        assert again.source == "perceived"
        assert again.charge_was_ambiguous == first.charge_was_ambiguous


class TestWhatIsSaidOfItsProtonation:
    def _said(self, got):
        from fastmdxplora.report.document import _findings_notes

        return _findings_notes({"ligand_chemistry": got.as_record()})[0]

    def test_a_file_given_to_setup_is_not_vouched_for(self, tmp_path):
        _study(tmp_path)
        said = self._said(_resolved(tmp_path))
        assert "resolved during setup" not in said
        assert "read from hit1.sdf, given to setup" in said and "no pKa was computed" in said

    def test_one_setup_protonated_names_its_ph(self, tmp_path):
        _study(tmp_path, file="BEN.sdf", parameters={"_ligand_protonation": [
            {"resname": "BEN", "ph": 6.5, "computed": True}]})
        assert "resolved during setup, protonated for pH 6.5" in self._said(
            _resolved(tmp_path))

    def test_one_with_nothing_to_titrate(self, tmp_path):
        _study(tmp_path, file="BEN.sdf", parameters={"_ligand_protonation": [
            {"resname": "BEN", "ph": 7.4, "computed": False}]})
        assert "no ionizable group" in self._said(_resolved(tmp_path))

    def test_an_older_setup_that_does_not_say_is_not_vouched_for(self, tmp_path):
        _study(tmp_path, file="BEN.sdf", heterogen_decisions=[
            {"component": "BEN", "action": "simulate"}])
        said = self._said(_resolved(tmp_path))
        assert "setup folder" in said and "pH" not in said and "given" not in said

    def test_an_older_analysis_record_is_not_repeated(self):
        from fastmdxplora.report.document import _findings_notes

        said = _findings_notes({"ligand_chemistry": {
            "source": "run", "confidence": "resolved during setup, at the pH simulated"}})
        assert "pH" not in said[0]


class TestAnUnboundLigandIsSaid:
    def test_the_recorded_sentence_is_in_the_report(self):
        from fastmdxplora.report.document import _findings_notes

        said = "The ligand touched no protein atom in the reference frame, so it had no site."
        assert said in _findings_notes({"site": {"not_measured": said}})

    @pytest.mark.parametrize("findings", [
        # As recorded by 2.6.1, and now.
        {"binding_modes": [{"interactions": [], "frames": 20, "fraction": 1.0}]},
        {"binding_modes": [], "binding_modes_seen": 0, "share_in_no_binding_mode": 1.0},
    ])
    def test_an_empty_mode_is_not_binding(self, findings):
        from fastmdxplora.report.document import _findings_notes

        notes = _findings_notes({**findings, "mode_transitions": {
            "observed_transitions": 0, "supported": False}})
        assert len(notes) == 1 and notes[0].startswith("No binding mode was seen")

    @pytest.mark.parametrize("extra", [
        {"binding_modes": [{"interactions": [], "fraction": 0.7},
                           {"interactions": ["salt_bridge:1-2"], "fraction": 0.3}]},
        {"binding_modes": [{"interactions": ["salt_bridge:1-2"], "fraction": 0.3}],
         "binding_modes_seen": 1, "share_in_no_binding_mode": 0.7},
    ])
    def test_the_most_common_mode_is_one_that_holds_something(self, extra):
        from fastmdxplora.report.document import _findings_notes

        joined = " ".join(_findings_notes(extra))
        assert "1 binding mode(s) seen; the most common held 30% of frames" in joined
        assert "In 70% of frames none" in joined

    def test_the_analysis_records_them_apart(self, tmp_path):
        """The complex, then its ligand moved off for half the frames."""
        from fastmdxplora.analysis.pl_interactions import ProteinLigandInteractions
        from tests.test_analyses_do_not_disturb_each_other import _system

        traj = _system()[:]
        traj.unitcell_vectors = None
        half = traj.n_frames // 2
        ligand = traj.topology.select("resname BEN")
        # Without bonds nothing says which carbons are apolar.
        atoms = list(traj.topology.atoms)
        for i in range(12):
            traj.topology.add_bond(atoms[4 * i + 1], atoms[4 * i + 3])
        for i in ligand[:-1]:
            traj.topology.add_bond(atoms[i], atoms[i + 1])
        place = traj.xyz[0, traj.topology.select("name CB")[5]]
        traj.xyz[:] = traj.xyz[0]
        traj.xyz[:, ligand] = place + [[0, 0, .35], [.15, 0, .35], [.3, 0, .35]]
        traj.xyz[half:, ligand] += 50.0
        analysis = ProteinLigandInteractions(
            ligand_resname="BEN", kinds=("hydrophobic",), output_dir=tmp_path / "pl")
        analysis.compute(traj)
        found = analysis.findings
        assert all(mode["interactions"] for mode in found["binding_modes"])
        assert found["binding_modes_seen"] == 1 and found["interactions_found"] > 0
        assert found["binding_modes"][0]["frames"] == half
        assert found["share_in_no_binding_mode"] == 0.5

        from fastmdxplora.report.document import _findings_notes
        assert "loss and the return of every interaction" in " ".join(_findings_notes(found))
