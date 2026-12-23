"""One study in several places: what must match, and what must not."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

import pytest

from fastmdxplora.validation.environments import (
    compare_environments,
    digest_of,
)


def _run(root: Path, name: str, *, config: dict, digest: str | None = "abc123",
         output_dir: str | None = None) -> Path:
    run = root / name
    run.mkdir(parents=True, exist_ok=True)
    payload = dict(config)
    payload["output_dir"] = output_dir or f"/scratch/{name}/run"
    (run / "resolved_config.yml").write_text(
        yaml.safe_dump(payload), encoding="utf-8")
    (run / "manifest.json").write_text("{}", encoding="utf-8")
    if digest:
        (run / "setup").mkdir(exist_ok=True)
        record = {"input": {"structure": {"sha256": digest}}}
        (run / "setup" / "setup_parameters.json").write_text(
            json.dumps(record), encoding="utf-8")
    return run


STUDY = {
    "setup": {"ph": 7.0, "heterogens": "auto"},
    "simulation": {"duration_ns": 20, "temperature_K": 300.0},
}


class TestWhatMustMatch:
    def test_the_same_study_in_two_places_agrees(self, tmp_path):
        runs = {
            "container": _run(tmp_path, "container", config=STUDY),
            "conda": _run(tmp_path, "conda", config=STUDY),
        }
        result = compare_environments(runs)

        assert result["agreed"] is True
        assert result["study_differences"] == {}
        assert result["input_digest"]["agree"] is True

    def test_a_default_resolving_differently_is_the_failure_it_catches(
            self, tmp_path):
        """The study said one thing and two machines heard two.

        This is the whole reason for comparing configurations rather than
        results: a difference here is unambiguous, where a difference in a
        trajectory could be the thermostat.
        """
        other = {"setup": {"ph": 7.0, "heterogens": "auto"},
                 "simulation": {"duration_ns": 20, "temperature_K": 310.0}}
        result = compare_environments({
            "container": _run(tmp_path, "container", config=STUDY),
            "wheel": _run(tmp_path, "wheel", config=other),
        })

        assert result["agreed"] is False
        assert "simulation.temperature_K" in result["study_differences"]
        assert result["study_differences"][
            "simulation.temperature_K"]["wheel"] == 310.0

    def test_different_inputs_are_not_the_same_study(self, tmp_path):
        """Whatever the configurations say.

        Two runs that began from different bytes are two studies, and a
        matching configuration makes that more dangerous rather than less.
        """
        result = compare_environments({
            "a": _run(tmp_path, "a", config=STUDY, digest="aaa"),
            "b": _run(tmp_path, "b", config=STUDY, digest="bbb"),
        })

        assert result["agreed"] is False
        assert result["input_digest"]["agree"] is False


class TestWhatMustNotBeReportedAsADifference:
    def test_paths_and_platforms_are_environmental(self, tmp_path):
        """They differ by construction.

        Reporting them alongside real discrepancies would bury the ones
        that matter under a list of directories.
        """
        result = compare_environments({
            "container": _run(tmp_path, "container", config=STUDY,
                              output_dir="/mnt/scratch/run"),
            "laptop": _run(tmp_path, "laptop", config=STUDY,
                           output_dir="/Users/a/run"),
        })

        assert result["agreed"] is True
        assert "output_dir" in result["environmental_differences"]
        assert result["study_differences"] == {}

    def test_results_are_declared_out_of_scope_with_the_reason(self, tmp_path):
        """The preparation is seeded; the dynamics diverge across platforms.

        Calling that a failure would make an honest limitation look like a
        defect, and leaving it unsaid would let a real difference hide
        behind it.
        """
        result = compare_environments({
            "a": _run(tmp_path, "a", config=STUDY),
            "b": _run(tmp_path, "b", config=STUDY),
        })
        note = result["what_is_not_compared"]

        assert "the dynamics seed does not fix" not in note
        assert "seeded by setup.random_seed" in note
        assert "prepare the same atoms again" in note
        assert "simulation.random_seed" in note
        assert "within the spread between replicas" in note


class TestWhatItRefuses:
    def test_one_environment_is_not_a_comparison(self, tmp_path):
        result = compare_environments(
            {"only": _run(tmp_path, "only", config=STUDY)})
        assert "at least two" in result["refused"]

    def test_a_directory_that_is_not_a_run(self, tmp_path):
        (tmp_path / "empty").mkdir()
        result = compare_environments({
            "real": _run(tmp_path, "real", config=STUDY),
            "empty": tmp_path / "empty",
        })
        assert "not a run this can compare" in result["refused"]

    def test_a_missing_digest_is_noted_rather_than_assumed_to_agree(
            self, tmp_path):
        result = compare_environments({
            "a": _run(tmp_path, "a", config=STUDY, digest="aaa"),
            "b": _run(tmp_path, "b", config=STUDY, digest=None),
        })
        assert result["input_digest"]["not_recorded_for"] == ["b"]


class TestTheDigestItself:
    def test_it_is_read_from_the_record_setup_writes(self, tmp_path):
        """Setup's own record, written by setup's own writer, is checked.

        The digest sits in ``setup/setup_parameters.json``; the run's
        ``manifest.json`` does not carry it, so a comparison reading only
        the manifest never checked this row.
        """
        from types import SimpleNamespace

        from fastmdxplora.provenance import structure_provenance
        from fastmdxplora.setup.pipeline import _write_manifest

        runs = {}
        for name, body in (("a", b"ATOM 1\n"), ("b", b"ATOM 2\n")):
            run = tmp_path / name
            (run / "setup").mkdir(parents=True)
            pdb = run / "in.pdb"
            pdb.write_bytes(body)
            orchestrator = SimpleNamespace(
                system=str(pdb),
                _structure_provenance=structure_provenance(
                    str(pdb), "file", pdb))
            _write_manifest(run / "setup", orchestrator, "file", {}, [], [])
            (run / "resolved_config.yml").write_text(
                yaml.safe_dump(STUDY), encoding="utf-8")
            (run / "manifest.json").write_text("{}", encoding="utf-8")
            runs[name] = run

        result = compare_environments(runs)
        digests = result["input_digest"]["digests"]

        assert digests["a"] == hashlib.sha256(b"ATOM 1\n").hexdigest()
        assert digests["b"] == hashlib.sha256(b"ATOM 2\n").hexdigest()
        assert result["input_digest"]["not_recorded_for"] == []
        assert result["input_digest"]["agree"] is False
        assert result["agreed"] is False

    def test_it_reads_the_file_not_its_name(self, tmp_path):
        path = tmp_path / "structure.pdb"
        path.write_bytes(b"ATOM\n")
        assert digest_of(path) == hashlib.sha256(b"ATOM\n").hexdigest()


class TestADrawnSeed:
    """Setup draws a seed where the study gave none and records it as
    `random_seed.drawn`; two places draw two seeds, which is not a
    difference in the study. The key the comparison named, `seed_source`,
    is written by nothing."""

    @staticmethod
    def _seeded(root: Path, name: str, seed: int, drawn: bool) -> Path:
        config = {**STUDY, "setup": {**STUDY["setup"], "random_seed": seed}}
        run = _run(root, name, config=config)
        record = {"input": {"structure": {"sha256": "abc123"}},
                  "random_seed": {"seed": seed, "drawn": drawn}}
        (run / "setup" / "setup_parameters.json").write_text(
            json.dumps(record), encoding="utf-8")
        return run

    def test_seeds_drawn_in_each_place_are_environmental(self, tmp_path):
        result = compare_environments({
            "a": self._seeded(tmp_path, "a", 11, drawn=True),
            "b": self._seeded(tmp_path, "b", 22, drawn=True),
        })
        assert result["agreed"] is True
        assert "setup.random_seed" in result["environmental_differences"]

    def test_seeds_the_study_gave_are_the_study(self, tmp_path):
        result = compare_environments({
            "a": self._seeded(tmp_path, "a", 11, drawn=False),
            "b": self._seeded(tmp_path, "b", 22, drawn=True),
        })
        assert result["agreed"] is False
        assert "setup.random_seed" in result["study_differences"]


class TestAPathInsideTheRun:
    """The analysis records the trajectory it read by its whole path, so
    one study run in two folders never agreed with itself."""

    TRAJECTORY = "simulation/production.dcd"
    TOPOLOGY = "simulation/trajectory_topology.pdb"

    def _ran_at(self, root: Path, name: str, folder: str, *, output: str | None = None,
                phases: tuple = ("setup", "simulation", "analysis"),
                trajectory: str | None = None, **more) -> Path:
        """A run recorded at ``folder``, standing somewhere else since."""
        analysis = {"trajectory": trajectory or f"{folder}/{self.TRAJECTORY}",
                    "topology": f"{folder}/{self.TOPOLOGY}", **more}
        run = _run(root, name, config={**STUDY, "output": output or folder,
                                       "analysis": analysis},
                   output_dir=output or folder)
        (run / "manifest.json").write_text(json.dumps({
            "output_dir": output or folder,
            "phases": [{"name": phase, "status": "ok"} for phase in phases]}),
            encoding="utf-8")
        return run

    def _compared(self, a: Path, b: Path) -> dict:
        return compare_environments({"a": a, "b": b})

    def test_two_folders_recorded_whole_agree_and_it_says_what_was_read(self, tmp_path):
        result = self._compared(self._ran_at(tmp_path, "a", "/home/x/runs/v7"),
                                self._ran_at(tmp_path, "b", "/scratch/y/v7"))
        assert result["agreed"] is True
        assert result["read_within_the_run"] == {
            "analysis.trajectory": {
                "a": {"folder": "/home/x/runs/v7", "path": self.TRAJECTORY},
                "b": {"folder": "/scratch/y/v7", "path": self.TRAJECTORY}},
            "analysis.topology": {
                "a": {"folder": "/home/x/runs/v7", "path": self.TOPOLOGY},
                "b": {"folder": "/scratch/y/v7", "path": self.TOPOLOGY}}}

    def test_a_relative_output_is_found_in_the_whole_paths(self, tmp_path):
        """As a run given `output: runs/v7` records itself."""
        result = self._compared(
            self._ran_at(tmp_path, "a", "/home/x/jcc/runs/v7", output="runs/v7"),
            self._ran_at(tmp_path, "b", "/home/x/lab/jcc/runs/v7", output="runs/v7"))
        assert result["agreed"] is True
        assert result["read_within_the_run"]["analysis.trajectory"]["b"] == {
            "folder": "/home/x/lab/jcc/runs/v7", "path": self.TRAJECTORY}

    def test_a_path_to_the_folder_the_run_stands_in_now(self, tmp_path):
        result = self._compared(
            self._ran_at(tmp_path, "a", str(tmp_path / "a"), output="elsewhere"),
            self._ran_at(tmp_path, "b", "/scratch/y/v7"))
        assert result["agreed"] is True

    def test_another_file_of_the_run_is_a_difference(self, tmp_path):
        result = self._compared(
            self._ran_at(tmp_path, "a", "/x/v7"),
            self._ran_at(tmp_path, "b", "/y/v7", trajectory="/y/v7/simulation/other.dcd"))
        assert result["agreed"] is False
        assert result["study_differences"] == {"analysis.trajectory": {
            "a": "/x/v7/simulation/production.dcd", "b": "/y/v7/simulation/other.dcd"}}
        assert "analysis.trajectory" in result["read_within_the_run"]

    def test_a_path_outside_the_run_stays_whole(self, tmp_path):
        result = self._compared(
            self._ran_at(tmp_path, "a", "/x/v7", reference="/x/inputs/ref.pdb"),
            self._ran_at(tmp_path, "b", "/y/v7", reference="/y/inputs/ref.pdb"))
        assert list(result["study_differences"]) == ["analysis.reference"]
        assert "analysis.reference" not in result["read_within_the_run"]

    def test_a_folder_whose_name_only_begins_the_same_is_outside(self, tmp_path):
        result = self._compared(
            self._ran_at(tmp_path, "a", "/x/v7", trajectory="/x/v7-old/simulation/p.dcd"),
            self._ran_at(tmp_path, "b", "/y/v7", trajectory="/y/v7-old/simulation/p.dcd"))
        assert list(result["study_differences"]) == ["analysis.trajectory"]

    def test_a_way_out_of_the_run_is_outside_it(self, tmp_path):
        result = self._compared(
            self._ran_at(tmp_path, "a", "/x/v7", trajectory="/x/v7/../in/p.dcd"),
            self._ran_at(tmp_path, "b", "/y/v7", trajectory="/y/v7/../in/p.dcd"))
        assert list(result["study_differences"]) == ["analysis.trajectory"]

    @pytest.mark.parametrize("output", ["../o2", "/k2/deep/../o2"])
    def test_an_output_given_with_dots_is_still_the_run_s_folder(self, tmp_path, output):
        result = self._compared(
            self._ran_at(tmp_path, "a", "/x/v7"),
            self._ran_at(tmp_path, "b", "/k2/deep/../o2", output=output))
        assert result["agreed"] is True
        out = self._compared(
            self._ran_at(tmp_path, "c", "/x/v7"),
            self._ran_at(tmp_path, "d", "/k2/deep/../o2", output=output,
                         trajectory="/k2/deep/../o2/simulation/../../in/p.dcd"))
        assert list(out["study_differences"]) == ["analysis.trajectory"]

    def test_an_analysis_of_another_run_of_the_same_name_is_not_its_own(self, tmp_path):
        """`output: run`, of the trajectory in another project's `run`: the
        manifest says no simulation was run here."""
        runs = [self._ran_at(tmp_path, name, f"/{name}/project/run", output="run",
                             phases=("analysis",)) for name in ("a", "b")]
        result = self._compared(*runs)
        assert result["agreed"] is False
        assert set(result["study_differences"]) == {"analysis.trajectory", "analysis.topology"}

    def test_paths_in_two_folders_are_not_one_run_s_own(self, tmp_path):
        runs = [self._ran_at(tmp_path, name, f"/{name}/one/run", output="run",
                             trajectory=f"/{name}/two/run/{self.TRAJECTORY}")
                for name in ("a", "b")]
        assert set(self._compared(*runs)["study_differences"]) == {
            "analysis.trajectory", "analysis.topology"}

    def test_the_same_words_inside_and_outside_are_not_the_same_file(self, tmp_path):
        result = self._compared(
            self._ran_at(tmp_path, "a", "/x/v7"),
            self._ran_at(tmp_path, "b", "/y/v7", trajectory=self.TRAJECTORY))
        assert list(result["study_differences"]) == ["analysis.trajectory"]
