"""Joining a segmented run, and the three ways it should not.

Concatenation is four lines. The refusals are the module.

The one that matters most is a gap, because it is the failure that most
looks like success: segments two and four concatenate perfectly with
three missing, and the result is not a shorter trajectory. It is a
trajectory with a jump in the middle that every analysis reads straight
through. Equilibration detection finds a transient that is really a
discontinuity; a correlation time computed across it means nothing.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from fastmdxplora.analysis.joining import join_segments, survey_segments
from fastmdxplora.refusals import MissingResultError, StudyError, refusal_of

try:
    import mdtraj

    HAVE_MDTRAJ = True
except ImportError:  # pragma: no cover
    HAVE_MDTRAJ = False


@unittest.skipUnless(HAVE_MDTRAJ, "MDTraj is not installed")

def _checkpoint(directory: Path, *, finished: bool, interval: int | None = None) -> None:
    from fastmdxplora.simulation.runner import seal_checkpoint, write_checkpoint_sidecar

    checkpoint = directory / "checkpoint.chk"
    checkpoint.write_bytes(b"x" * 10)
    seal_checkpoint(checkpoint)
    write_checkpoint_sidecar(checkpoint, stage="production", step=1000, ensemble="nvt",
                             temperature_K=300.0, timestep_fs=2.0, finished=finished,
                             trajectory_interval_steps=interval)

class TestJoiningRefusesWhatItShould(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def segment(self, index, *, frames=10, finished=True, study="A",
                trajectory=True):
        directory = self.root / f"segment-{index:03d}" / "simulation"
        directory.mkdir(parents=True)
        topology = mdtraj.Topology()
        chain = topology.add_chain()
        residue = topology.add_residue("AR", chain)
        for atom in range(5):
            topology.add_atom(f"AR{atom}", mdtraj.element.argon, residue)
        xyz = np.random.default_rng(index).random((frames, 5, 3)).astype(np.float32)
        trace = mdtraj.Trajectory(xyz, topology)
        trace[0].save_pdb(str(directory / "topology.pdb"))
        if trajectory:
            trace.save_dcd(str(directory / "production.dcd"))
        # What the runner leaves either way: a sealed checkpoint, whose
        # sidecar says whether the run reached its end. A killed run's last
        # checkpoint is sealed too; only the sidecar tells the two apart.
        _checkpoint(directory, finished=finished)
        (directory / "resolved_config.yml").write_text(
            f"setup:\n  ph: 7.{0 if study == 'A' else 5}\n"
            f"systems:\n- id: a\n"
            f"simulation:\n  production_steps: {1000 * (index + 1)}\n"
            f"  minimize: false\n")

    def test_a_clean_run_joins(self):
        for index in range(3):
            self.segment(index)
        record = join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(record["frames"], 30)
        self.assertEqual(record["segments"], [0, 1, 2])
        self.assertFalse(record["ran_through"])

    def test_the_join_records_itself_beside_the_output(self):
        # A joined trajectory is derived, and a reader should see that
        # without opening the file or inferring it from a directory name.
        for index in range(2):
            self.segment(index)
        join_segments(self.root, self.root / "joined.dcd")
        self.assertTrue((self.root / "joined.dcd.join.json").is_file())

    def test_a_gap_refuses(self):
        for index in (0, 1, 3):
            self.segment(index)
        with self.assertRaises(StudyError) as caught:
            join_segments(self.root, self.root / "joined.dcd")
        self.assertIn("2", refusal_of(caught.exception).message)

    def test_a_run_that_does_not_start_at_zero_refuses(self):
        for index in (1, 2):
            self.segment(index)
        with self.assertRaises(StudyError):
            join_segments(self.root, self.root / "joined.dcd")

    def test_an_unfinished_segment_refuses(self):
        # A checkpoint written along the way and none at the end means the
        # process died partway, and the trajectory ends wherever it died
        # with nothing in the file to say so.
        for index in range(3):
            self.segment(index, finished=(index != 1))
        with self.assertRaises(MissingResultError) as caught:
            join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(refusal_of(caught.exception).code,
                         "simulation.resume.unsealed")

    def _recorded(self, index, *, frames, step, finished=True, interval=100):
        """A segment holding ``frames`` whose record is of ``step`` steps."""
        from fastmdxplora.simulation.runner import write_checkpoint_sidecar

        self.segment(index, frames=frames)
        write_checkpoint_sidecar(
            self.root / f"segment-{index:03d}" / "simulation" / "checkpoint.chk",
            stage="production", step=step, ensemble="nvt", temperature_K=300.0,
            timestep_fs=2.0, finished=finished, trajectory_interval_steps=interval)

    def test_a_segment_shorter_than_its_record_refuses(self):
        """Its file cut short, the next piece followed on as if nothing was
        missing: 60 frames gone at the join, every later frame 12 ps early."""
        for finished, keep in ((True, None), (False, {0: 10})):
            with self.subTest(finished=finished):
                self.setUp()
                self._recorded(0, frames=7, step=1000, finished=finished)
                self._recorded(1, frames=10, step=1000)
                with self.assertRaises(MissingResultError) as caught:
                    join_segments(self.root, self.root / "joined.dcd", keep_frames=keep)
                said = refusal_of(caught.exception).message
                self.assertIn("segment-000/simulation/production.dcd holds 7 frames; "
                              "its run recorded 10. ", said)
                # Its frames alone are not the study.
                self.assertNotIn("fastmdx analyze", said)
                self.assertIn("run the study again in a new folder", said)
                self.assertEqual(refusal_of(caught.exception).code,
                                 "simulation.resume.frames_missing")
                self.assertFalse((self.root / "joined.dcd").exists())

    def test_a_last_segment_shorter_than_its_record_is_said(self):
        # Nothing follows it, so nothing is out of place.
        from fastmdxplora.analysis.joining import frames_missing, logger

        self._recorded(0, frames=10, step=1000)
        self._recorded(1, frames=6, step=1000)
        with self.assertLogs(logger, level="WARNING") as logs:
            record = join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(record["frames"], 16)
        self.assertEqual(record["missing_at_the_end"], 4)
        self.assertIn("holds 6 frames where its run recorded 10", logs.output[0])
        self.assertIsNone(frames_missing(self.root, but_the_last=True))
        from fastmdxplora.analysis.joining import missing_at_the_end

        (self.root / "joined").mkdir()
        (self.root / "joined" / "joined.json").write_text(json.dumps(record))
        self.assertEqual(missing_at_the_end(self.root), 4)
        # An extension would follow it, and is refused before it runs; only
        # it has to be run again.
        said = frames_missing(self.root)
        self.assertIn("segment-001/simulation/production.dcd holds 6 frames", said)
        self.assertIn("move segment-001 and any segment after it out", said)

    def test_a_join_made_while_it_was_whole_is_kept(self):
        """Joined again after its last piece was cut, the only copy of the
        frames lost was written over."""
        self._recorded(0, frames=10, step=1000)
        self._recorded(1, frames=10, step=1000)
        joined = self.root / "joined.dcd"
        self.assertEqual(join_segments(self.root, joined)["frames"], 20)
        whole = joined.read_bytes()
        file = self.root / "segment-001" / "simulation" / "production.dcd"
        mdtraj.load(str(file), top=str(file.with_name("topology.pdb")))[:6].save_dcd(str(file))
        self.assertEqual(join_segments(self.root, joined)["frames"], 20)
        self.assertEqual(joined.read_bytes(), whole)
        joined.write_bytes(whole[: len(whole) // 2])
        self.assertEqual(join_segments(self.root, joined)["frames"], 16)

    def test_a_file_with_no_whole_frame_or_gone_holds_none(self):
        """What a full disk leaves: MDTraj cannot open it, which read as
        nothing to compare, and the extension ran before the join failed."""
        from fastmdxplora.analysis.joining import frames_missing

        for index in (0, 1):
            for left in (0, 100, None):
                with self.subTest(index=index, left=left):
                    self.setUp()
                    self._recorded(0, frames=10, step=1000)
                    self._recorded(1, frames=10, step=1000)
                    file = (self.root / f"segment-{index:03d}" / "simulation"
                            / "production.dcd")
                    if left is None:
                        file.unlink()
                    else:
                        file.write_bytes(file.read_bytes()[:left])
                    said = frames_missing(self.root)
                    self.assertIn("is not there" if left is None
                                  else "holds no frame that can be read", said)
                    with self.assertRaises(MissingResultError):
                        join_segments(self.root, self.root / "joined.dcd")

    def _older(self, folder, *, step, planned, equilibration=0):
        """Its record as written before the checkpoint named its interval:
        the interval is in the run's own record."""
        import json

        side = folder / "simulation" / "checkpoint.chk.json"
        record = json.loads(side.read_text())
        del record["trajectory_interval_steps"]
        side.write_text(json.dumps({**record, "step": step}))
        (folder / "simulation" / "simulation_parameters.json").write_text(json.dumps(
            {"parameters": {"trajectory_interval_steps": 100, "timestep_fs": 2.0}}))
        (folder / "resolved_config.yml").write_text(
            "systems:\n- system: a.pdb\nsimulation:\n  timestep_fs: 2.0\n"
            f"  production_steps: {planned}\n  nvt_steps: {equilibration}\n"
            "  npt_steps: 0\n  trajectory_interval_steps: 100\n")

    def test_an_older_record_is_counted_too(self):
        """Its finished piece cut short was joined with nothing said, and
        its own trajectory gone, the extension ran before the join failed."""
        from fastmdxplora.analysis.joining import frames_missing

        self._recorded(0, frames=7, step=1000)
        (self.root / "segment-000").rename(self.root / "s")
        study = self.root / "s"
        self._older(study, step=1000, planned=1000)
        self.assertIn("holds 7 frames; its run recorded 10", frames_missing(study))
        (study / "simulation" / "production.dcd").unlink()
        self.assertIn("is not there; its run recorded 10 frames", frames_missing(study))

    def test_an_oldest_record_s_equilibration_is_not_counted(self):
        # Its step counted the whole run: 10 frames of production, whole.
        from fastmdxplora.analysis.joining import frames_missing

        self._recorded(0, frames=10, step=1500)
        self._older(self.root / "segment-000", step=1500, planned=1000, equilibration=500)
        self.assertIsNone(frames_missing(self.root))

    def test_a_study_whose_own_trajectory_is_gone_is_said(self):
        from fastmdxplora.analysis.joining import frames_missing

        self._recorded(0, frames=10, step=1000)
        (self.root / "segment-000").rename(self.root / "s")
        study = self.root / "s"
        self.assertIsNone(frames_missing(study))
        (study / "simulation" / "production.dcd").unlink()
        self.assertIn("s/simulation/production.dcd is not there", frames_missing(study))

    def test_a_finished_segment_with_no_checkpoint_record_is_counted(self):
        from fastmdxplora.analysis.joining import frames_missing

        for index in (0, 1):
            self._recorded(index, frames=9 + index, step=1000)
        simulation = self.root / "segment-000" / "simulation"
        (simulation / "checkpoint.chk.json").unlink()
        (simulation / "state_final.xml").write_text("")
        (simulation / "simulation_parameters.json").write_text(
            json.dumps({"n_production_frames": 10}))
        self.assertIn("holds 9 frames; its run recorded 10", frames_missing(self.root))

    def test_frames_past_a_checkpoint_or_between_two_are_not_missing(self):
        from fastmdxplora.analysis.joining import frames_missing

        self._recorded(0, frames=13, step=1040, finished=False)
        self._recorded(1, frames=10, step=1000)
        self.assertIsNone(frames_missing(self.root, {0: 10}))
        self.assertEqual(join_segments(self.root, self.root / "joined.dcd",
                                       keep_frames={0: 10})["frames"], 20)

    def test_segments_at_different_spacings_refuse(self):
        # What a continuation left to choose its own interval wrote: the
        # parent every 500 steps, the remainder every 250.
        for index, interval in ((0, 500), (1, 250)):
            self.segment(index)
            _checkpoint(self.root / f"segment-{index:03d}" / "simulation",
                        finished=True, interval=interval)
        with self.assertRaises(StudyError) as caught:
            join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(refusal_of(caught.exception).code, "simulation.resume.interval_differs")

    def test_one_spacing_is_recorded_with_its_time(self):
        for index in range(2):
            self.segment(index)
            _checkpoint(self.root / f"segment-{index:03d}" / "simulation",
                        finished=True, interval=500)
        record = join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(record["trajectory_interval_steps"], 500)
        self.assertEqual(record["saving_interval_ps"], 1.0)

    def test_a_run_that_chose_its_own_step_records_no_time(self):
        # A variable-step integrator's frames are a fixed number of steps
        # apart, not a fixed time; its sidecar's timestep is where it began.
        for index in range(2):
            self.segment(index)
            folder = self.root / f"segment-{index:03d}" / "simulation"
            _checkpoint(folder, finished=True, interval=500)
            config = folder / "resolved_config.yml"
            config.write_text(config.read_text() + "  integrator: variable_langevin\n")
        record = join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(record["trajectory_interval_steps"], 500)
        self.assertIsNone(record["saving_interval_ps"])

    def test_segments_from_two_studies_refuse(self):
        # Two runs of the same length under different settings leave
        # directories that look alike and concatenate without complaint.
        for index in range(3):
            self.segment(index, study=("A" if index < 2 else "B"))
        with self.assertRaises(StudyError) as caught:
            join_segments(self.root, self.root / "joined.dcd")
        self.assertIn("same study", refusal_of(caught.exception).message)

    def test_settings_that_vary_by_design_do_not_look_like_two_studies(self):
        # Production steps, minimize and resume_from differ between
        # segments on purpose. Hashing the resolved config whole would say
        # every segment came from a different study, which is backwards.
        for index in range(3):
            self.segment(index)
        pieces = survey_segments(self.root)
        self.assertEqual(len({p.config_digest for p in pieces}), 1)

    def test_a_finished_segment_with_no_frames_refuses(self):
        for index in range(3):
            self.segment(index, trajectory=(index != 2))
        with self.assertRaises(MissingResultError):
            join_segments(self.root, self.root / "joined.dcd")

    def test_nothing_to_join_says_so(self):
        with self.assertRaises(MissingResultError) as caught:
            join_segments(self.root, self.root / "joined.dcd")
        self.assertIn("single piece", refusal_of(caught.exception).message)

    def test_surveying_does_not_require_a_joinable_run(self):
        # Somebody coming back to a campaign that stopped overnight wants
        # to see the state before committing to producing a file from it.
        for index in (0, 2):
            self.segment(index, finished=(index == 0))
        pieces = survey_segments(self.root)
        self.assertEqual([p.index for p in pieces], [0, 2])
        self.assertTrue(pieces[0].usable)
        self.assertFalse(pieces[1].usable)


@unittest.skipUnless(HAVE_MDTRAJ, "MDTraj is not installed")
class TestTheRefusalSeesWhereARunPutsItsConfig(unittest.TestCase):
    """The two-studies check against the layout a run actually leaves.

    Every other test here hand-writes a config into the segment's
    simulation subdirectory. A run does not put it there: the orchestrator
    writes `resolved_config.yml` at the root of its output directory, and
    a segment's output directory is `segment-NNN/`. Looking only in
    `segment-NNN/simulation/` found nothing on every real run, every
    digest came back empty, and the refusal that stops two studies being
    concatenated -- the failure this module exists to prevent, and the one
    that most looks like success -- could not fire.

    It could not be caught by the fixtures above because they put the file
    where the reader was looking.
    """

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def segment(self, index, *, ph=7.0, frames=10):
        """A segment laid out the way a run leaves one.

        Complete enough to join, so that when the join is refused the
        refusal is the reason and not a missing file.
        """
        from fastmdxplora.config import write_resolved_config

        directory = self.root / f"segment-{index:03d}"
        simulation = directory / "simulation"
        simulation.mkdir(parents=True)
        topology = mdtraj.Topology()
        chain = topology.add_chain()
        residue = topology.add_residue("AR", chain)
        for atom in range(5):
            topology.add_atom(f"AR{atom}", mdtraj.element.argon, residue)
        xyz = np.random.default_rng(index).random(
            (frames, 5, 3)).astype(np.float32)
        trace = mdtraj.Trajectory(xyz, topology)
        trace[0].save_pdb(str(simulation / "topology.pdb"))
        trace.save_dcd(str(simulation / "production.dcd"))
        _checkpoint(simulation, finished=True)
        options = {"setup": {"ph": ph},
                   "simulation": {"production_steps": 1000 * (index + 1)}}
        if index:
            options["simulation"].update(
                minimize=False, nvt_steps=0, npt_steps=0,
                resume_from=f"../segment-{index - 1:03d}/checkpoint.chk")
        write_resolved_config(
            {"system": "p.pdb", "output": str(directory), "options": options},
            directory)
        return directory

    def test_a_segment_is_recognised_as_a_study(self):
        self.segment(0)
        self.assertTrue(survey_segments(self.root)[0].config_digest)

    def test_segments_of_one_study_agree(self):
        """Steps, minimize, the NVT and NPT counts and resume_from all
        differ between segments by design, and a full resolved config
        names every one of them rather than leaving them out."""
        for index in range(3):
            self.segment(index)
        pieces = survey_segments(self.root)
        self.assertEqual(len({p.config_digest for p in pieces}), 1)

    def test_segments_of_one_study_join(self):
        """The other half of the claim: nothing here blocks a good join,
        so a refusal below is the digest and not a missing file."""
        for index in range(3):
            self.segment(index)
        record = join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(record["frames"], 30)

    def test_a_segment_from_another_study_refuses(self):
        for index in range(3):
            self.segment(index, ph=(7.0 if index < 2 else 6.0))
        with self.assertRaises(StudyError) as caught:
            join_segments(self.root, self.root / "joined.dcd")
        self.assertIn("same study", refusal_of(caught.exception).message)

    def test_a_config_in_the_simulation_directory_is_still_read(self):
        """A hand-assembled campaign tends to put it there."""
        directory = self.segment(0)
        (directory / "simulation" / "resolved_config.yml").write_text(
            (directory / "resolved_config.yml").read_text(encoding="utf-8"),
            encoding="utf-8")
        (directory / "resolved_config.yml").unlink()
        self.assertTrue(survey_segments(self.root)[0].config_digest)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()

    def test_the_record_says_where_the_joins_fall_in_frames(self):
        # The only thing the joined file cannot be asked for afterwards,
        # and the thing summarise_segments needs to split on. Without it
        # the join record is a list of segment numbers nothing can locate.
        for index in range(3):
            self.segment(index, frames=10)
        record = join_segments(self.root, self.root / "joined.dcd")
        self.assertEqual(record["joins"], [10, 20])

    def test_the_joins_can_be_handed_straight_to_the_statistics(self):
        import numpy as np

        from fastmdxplora.statistics import summarise_segments

        for index in range(4):
            self.segment(index, frames=400)
        record = join_segments(self.root, self.root / "joined.dcd")
        rng = np.random.default_rng(0)
        series = np.concatenate(
            [rng.normal(loc=i * 0.1, size=400) for i in range(4)])
        pooled, why = summarise_segments(series, record["joins"])
        self.assertIsNone(why)
        self.assertEqual(pooled.contributing, 4)


class TestJoiningOffersItself(unittest.TestCase):
    """The last step nobody remembers.

    A campaign leaves one directory per segment, which is right for crash
    safety, and then joining is a separate command that has to be run. So
    it is not, and six months later somebody analyses segment zero and
    calls it the run.
    """

    def setUp(self):
        from fastmdxplora.agent import Queue

        self.root = Path(tempfile.mkdtemp())
        self.queue = Queue(self.root / "queue.db")
        self.config = {
            "systems": [{"id": "a", "system": "1UBQ"}],
            "simulation": {"duration_ns": 40, "timestep_fs": 4},
        }

    def tearDown(self):
        self.queue.close()

    def run_campaign(self, **studies):
        from fastmdxplora.agent import study_runner, submit_study, work

        for study, segments in studies.items():
            submit_study(self.queue, "c", self.config, study=study,
                         segments=segments)
        return work(self.queue,
                    study_runner(self.root / "runs", queue=self.queue,
                                 explore=lambda **kw: {"ok": True}),
                    campaign="c")

    def test_the_worker_says_what_is_ready(self):
        report = self.run_campaign(segmented=4)
        self.assertEqual(report.ready_to_join, ["segmented"])

    def test_a_study_that_ran_whole_is_not_offered(self):
        # Its trajectory is already whole, and offering to join it would
        # teach a reader to ignore the offer.
        report = self.run_campaign(whole=1)
        self.assertEqual(report.ready_to_join, [])

    def test_a_campaign_still_running_offers_nothing(self):
        from fastmdxplora.agent import study_runner, submit_study, work

        submit_study(self.queue, "c", self.config, study="s", segments=4)
        report = work(self.queue,
                      study_runner(self.root / "runs", queue=self.queue,
                                   explore=lambda **kw: {"ok": True}),
                      campaign="c", max_jobs=2)
        self.assertEqual(report.ready_to_join, [])

    def test_an_abandoned_chain_is_not_offered(self):
        # Abandoned segments never ran, so the study is not finished and
        # joining it would produce a trajectory that stops early with
        # nothing saying so.
        from fastmdxplora.agent import study_runner, submit_study, work

        submit_study(self.queue, "c", self.config, study="s", segments=6)
        work(self.queue,
             study_runner(self.root / "runs", queue=self.queue,
                          explore=lambda **kw: {"ok": True}),
             campaign="c", max_jobs=2,
             watch=lambda job, result: "gone wrong" if job.segment == 1
             else None)
        from fastmdxplora.agent import finished_studies

        self.assertEqual(finished_studies(self.queue, "c"), [])

    def test_joining_a_campaign_skips_what_is_already_whole(self):
        from fastmdxplora.agent import join_finished

        self.run_campaign(segmented=3, whole=1)
        outcome = join_finished(self.queue, "c", self.root / "runs")
        self.assertEqual(outcome["already_whole"], ["whole"])

    def test_one_study_refusing_does_not_stop_the_others(self):
        # One study's problem says nothing about the next one's, and a
        # campaign of forty candidates should not become however many came
        # before the first awkward one.
        from fastmdxplora.agent import join_finished

        self.run_campaign(a=3, b=3)
        outcome = join_finished(self.queue, "c", self.root / "runs")
        # The stub wrote no trajectories, so both refuse -- and both are
        # reported, rather than the first ending the loop.
        self.assertEqual(sorted(outcome["refused"]), ["a", "b"])
        for record in outcome["refused"].values():
            self.assertIn("code", record)
