"""A platform that is not there is worth a sentence.

OpenMM skips a platform it cannot find, and the skip is silent. On a cluster
with two L40S, it offered `Reference` alone and reported no load failures --
because with `OPENMM_PLUGIN_DIR` unset it had not looked, so there was nothing
to fail. A run would have finished, correct and about a hundred times slower,
with nothing anywhere saying why.

That is the same shape as the defects this software has had: an answer that
looks like an answer. The remedy is the same too -- say what was found, and
where something is missing, say what is known about why.
"""

from __future__ import annotations

import json
import logging
import types

import pytest


from fastmdxplora.refusals import BackendUnavailable
from fastmdxplora.simulation import runner
from fastmdxplora.simulation.runner import _say_what_is_available


class _Platform:
    def __init__(self, names, failures):
        self._names, self._failures = names, failures

    def getNumPlatforms(self):
        return len(self._names)

    def getPlatform(self, index):
        name = self._names[index]
        return type("P", (), {"getName": lambda self, n=name: n})()

    def getPluginLoadFailures(self):
        return self._failures


def _openmm(names, failures=()):
    return {"openmm": type("MM", (), {"Platform": _Platform(names, list(failures))})()}


WANTED = ["CUDA", "OpenCL", "CPU"]


class TestItNamesWhatWasFound:
    def test_the_available_platforms_are_listed(self, caplog) -> None:
        with caplog.at_level(logging.INFO):
            _say_what_is_available(_openmm(["Reference", "CPU", "CUDA"]), WANTED)
        assert "Reference, CPU, CUDA" in caplog.text

    def test_nothing_more_is_said_when_nothing_is_missing(self, caplog) -> None:
        with caplog.at_level(logging.INFO):
            _say_what_is_available(_openmm(["Reference", "CPU", "CUDA"]), WANTED)
        assert "did not load" not in caplog.text
        assert "OPENMM_PLUGIN_DIR" not in caplog.text


class TestItSaysWhyOneIsMissing:
    def test_a_load_failure_is_repeated_verbatim(self, caplog) -> None:
        """The line that ends the investigation: on the cluster this was
        `libcuda.so.1: cannot open shared object file`, which says the driver
        is absent -- correct on a head node, and the whole answer."""
        failure = ("Error loading library /opt/.../libOpenMMCUDA.so: "
                   "libcuda.so.1: cannot open shared object file")
        with caplog.at_level(logging.INFO):
            _say_what_is_available(_openmm(["Reference", "CPU"], [failure]), WANTED)
        assert "libcuda.so.1" in caplog.text

    def test_no_failures_and_no_cpu_means_nothing_was_tried(self, caplog) -> None:
        """The case that cost an hour. An absent CPU platform with no
        reported failure is not a missing library -- it is a directory that
        was never read."""
        with caplog.at_level(logging.INFO):
            _say_what_is_available(_openmm(["Reference"]), WANTED)
        assert "OPENMM_PLUGIN_DIR" in caplog.text
        assert "none was tried" in caplog.text

    def test_a_gpu_absent_on_its_own_says_nothing_about_the_path(
            self, caplog) -> None:
        """CPU present and CUDA absent on a machine with no GPU is ordinary.
        Suggesting a plugin path there would send somebody after nothing."""
        with caplog.at_level(logging.INFO):
            _say_what_is_available(_openmm(["Reference", "CPU"]), WANTED)
        assert "OPENMM_PLUGIN_DIR" not in caplog.text


HIP_FAILURES = [f"Error loading library /env/lib/plugins/libOpenMM{name}HIP.so: "
                "libhiprtc.so.6: cannot open shared object file"
                for name in ("", "RPMD", "Drude", "Amoeba")]


class TestOnlyWhatChangedTheChoiceIsSaid:
    def test_a_cuda_machine_is_not_told_about_amd_libraries(self, caplog) -> None:
        """What a CUDA workstation printed on every run: the four AMD plugins
        OpenMM ships, none asked for, as green information above the line
        saying CUDA was selected. No OpenCL made every failure look relevant."""
        with caplog.at_level(logging.INFO):
            _say_what_is_available(_openmm(["Reference", "CPU", "CUDA"], HIP_FAILURES), WANTED)
        assert "did not load" not in caplog.text
        assert "Reference, CPU, CUDA" in caplog.text


def _failures(platform, library):
    """What OpenMM 8.4's conda-forge build says of a platform's plugins."""
    return [f"Error loading library /env/lib/plugins/libOpenMM{kind}{platform}.so: "
            f"{library}: cannot open shared object file: No such file or directory"
            for kind in ("", "RPMD", "Drude", "Amoeba")]


class TestAMissingGPUIsOneLineThatSaysWhatItMeans:
    """Four CUDA plugins with no NVIDIA driver were four warnings, shown as
    "4 problems" with a healthy run on any laptop or CPU node."""

    @staticmethod
    def _said(caplog, failures, *, gpu=False, asked_for=False, monkeypatch, wanted=WANTED):
        monkeypatch.setattr(runner, "_nvidia_gpu_seen", lambda: gpu)
        with caplog.at_level(logging.DEBUG):
            _say_what_is_available(_openmm(["Reference", "CPU"], failures), wanted,
                                   asked_for=asked_for)
        assert sum(r.levelno == logging.DEBUG for r in caplog.records) == len(failures)
        return [(r.levelno, r.getMessage().strip()) for r in caplog.records
                if r.levelno > logging.DEBUG][1:]

    def test_no_driver_and_no_gpu_is_information(self, caplog, monkeypatch):
        said = self._said(caplog, _failures("CUDA", "libcuda.so.1") + HIP_FAILURES,
                          monkeypatch=monkeypatch)
        assert said == [(logging.INFO, (
            "No NVIDIA driver on this computer, so OpenMM does not offer CUDA (libcuda.so.1: "
            "cannot open shared object file: No such file or directory). Nothing is wrong if "
            "it has no NVIDIA GPU."))]

    def test_asked_for_it_is_a_warning(self, caplog, monkeypatch):
        (level, text), = self._said(caplog, _failures("CUDA", "libcuda.so.1"), asked_for=True,
                                    monkeypatch=monkeypatch, wanted=["CUDA"])
        assert level == logging.WARNING
        assert "libcuda.so.1" in text and "Nothing is wrong" not in text

    @pytest.mark.parametrize("asked_for", [False, True])
    def test_a_gpu_that_would_go_unused_is_a_warning(self, caplog, monkeypatch, asked_for):
        (level, text), = self._said(caplog, _failures("CUDA", "libcuda.so.1"), gpu=True,
                                    asked_for=asked_for, monkeypatch=monkeypatch)
        assert level == logging.WARNING
        assert "has an NVIDIA GPU" in text and "`--nv`" in text

    @pytest.mark.parametrize(("gpu", "asked_for", "level"), [
        (False, False, logging.INFO), (True, False, logging.WARNING),
        (False, True, logging.WARNING)])
    def test_another_library_is_named(self, caplog, monkeypatch, gpu, asked_for, level):
        said = self._said(caplog, _failures("CUDA", "libnvrtc.so.12"), gpu=gpu,
                          asked_for=asked_for, monkeypatch=monkeypatch)
        assert [one[0] for one in said] == [level]
        assert "libnvrtc.so.12" in said[0][1] and "driver" not in said[0][1]

    def test_a_driver_that_is_there_and_does_not_load_is_not_called_absent(
            self, caplog, monkeypatch):
        broken = ["Error loading library /env/lib/plugins/libOpenMMCUDA.so: "
                  "/usr/lib/libcuda.so.1: file too short"]
        (level, text), = self._said(caplog, broken, gpu=True, monkeypatch=monkeypatch)
        assert level == logging.WARNING
        assert "file too short" in text and "not found" not in text

    def test_the_cause_is_said_not_what_follows_from_it(self, caplog, monkeypatch):
        follows = ("Error loading library /env/lib/plugins/libOpenMMAmoebaCUDA.so: "
                   "libOpenMMCUDA.so: cannot open shared object file")
        (_, text), = self._said(caplog, [follows, _failures("CUDA", "libnvrtc.so.12")[0]],
                                monkeypatch=monkeypatch)
        assert "libnvrtc.so.12" in text

    def test_an_nvidia_gpu_does_not_make_opencl_a_warning(self, caplog, monkeypatch):
        (level, _), = self._said(caplog, _failures("OpenCL", "libOpenCL.so.1"), gpu=True,
                                 monkeypatch=monkeypatch)
        assert level == logging.INFO

    @pytest.mark.parametrize(("files", "seen"), [
        ({}, False),
        ({"proc/driver/nvidia/version": ""}, True),
        ({"dev/nvidia0": ""}, True),
        ({"dev/nvidiactl": ""}, False),
        ({"usr/lib/wsl/lib/nvidia-smi": ""}, True),
        ({"sys/bus/pci/devices/a/vendor": "0x10de\n",
          "sys/bus/pci/devices/a/class": "0x030200\n"}, True),
        # Its sound device, and another maker's GPU.
        ({"sys/bus/pci/devices/a/vendor": "0x10de\n",
          "sys/bus/pci/devices/a/class": "0x040300\n"}, False),
        ({"sys/bus/pci/devices/a/vendor": "0x1002\n",
          "sys/bus/pci/devices/a/class": "0x030000\n"}, False),
        # A device that cannot be read never stops a run, nor hides a card.
        ({"sys/bus/pci/devices/a/class": "0x030000\n"}, False),
        ({"sys/bus/pci/devices/a/class": "0x030000\n",
          "sys/bus/pci/devices/c/class": "0x030000\n",
          "sys/bus/pci/devices/b/vendor": "0x10de\n",
          "sys/bus/pci/devices/b/class": "0x030000\n"}, True),
    ], ids=["none", "driver", "node", "control", "wsl", "card", "sound", "amd", "unreadable",
            "one unreadable"])
    def test_a_gpu_is_seen_with_or_without_its_driver(self, monkeypatch, tmp_path, files, seen):
        for name, text in files.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text, encoding="utf-8")
        monkeypatch.setattr(runner, "Path", lambda path: tmp_path / str(path).lstrip("/"))
        assert runner._nvidia_gpu_seen() is seen

    def test_each_platform_has_its_own_line(self, caplog, monkeypatch):
        said = self._said(caplog, _failures("CUDA", "libcuda.so.1")
                          + _failures("OpenCL", "libOpenCL.so.1"), monkeypatch=monkeypatch)
        assert [one[0] for one in said] == [logging.INFO, logging.INFO]
        assert "OpenMM does not offer OpenCL" in said[1][1]

    def test_a_plugin_of_no_platform_is_still_a_warning(self, caplog, monkeypatch):
        said = self._said(caplog, ["Error loading library /env/lib/plugins/libOpenMMPlumed.so: "
                                   "libplumed.so: cannot open"], monkeypatch=monkeypatch)
        assert said[0][0] == logging.WARNING and "libplumed.so" in said[0][1]

    @pytest.mark.parametrize(("requested", "asked_for"), [("auto", False), ("CUDA", True)])
    def test_the_choice_says_whether_it_was_asked_for(self, monkeypatch, requested, asked_for):
        seen = {}
        monkeypatch.setattr(runner, "_say_what_is_available",
                            lambda omm, wanted, *, asked_for: seen.update(asked_for=asked_for))
        with pytest.raises(BackendUnavailable) as refused:
            runner.select_platform(_openmm(["Reference"]), requested=requested)
        assert seen == {"asked_for": asked_for}
        assert "set OPENMM_PLUGIN_DIR" in str(refused.value)
        assert "Reference" not in str(refused.value)

    def test_the_refusal_offers_what_can_be_asked_for(self):
        with pytest.raises(BackendUnavailable) as refused:
            runner.select_platform(_openmm(["Reference", "CPU", "OpenCL"]), requested="CUDA")
        assert str(refused.value) == (
            "No usable OpenMM platform among CUDA: OpenMM offers CPU, OpenCL here. Ask for CPU "
            "or OpenCL, or `auto` for the fastest. CUDA needs its driver and an OpenMM build "
            "that has it.")
        assert refused.value.refusal.details == {"requested": "CUDA",
                                                 "available": ["CPU", "OpenCL"],
                                                 "step": (
            "Ask for CPU or OpenCL, or `auto` for the fastest. CUDA needs its driver and an "
            "OpenMM build that has it.")}

    def test_a_folder_never_read_is_said_to_one_asking_for_cuda_too(self, caplog):
        with caplog.at_level(logging.INFO):
            _say_what_is_available(_openmm(["Reference"]), ["CUDA"], asked_for=True)
        assert "OPENMM_PLUGIN_DIR" in caplog.text


@pytest.mark.parametrize("absent", [[], ["PDBFixer"], ["OpenMM", "PDBFixer"]])
def test_a_platform_not_offered_is_not_said_as_openmm_not_installed(
        tmp_path, monkeypatch, absent):
    """`--platform CUDA` on a computer without it ended in "OpenMM not
    installed" and "list index out of range", its own refusal only in the
    log's traceback."""
    from fastmdxplora import dependencies
    from fastmdxplora.simulation import pipeline

    refusal = BackendUnavailable("No usable OpenMM platform among CUDA.",
                                 code="environment.platform.unavailable")

    def run(*args, **kwargs):
        raise refusal

    monkeypatch.setattr(runner, "run_simulation", run)
    monkeypatch.setattr(pipeline, "missing_dependencies", lambda: [
        one for one in dependencies.CHEMISTRY_DEPENDENCIES if one.label in absent])
    setup = tmp_path / "setup"
    setup.mkdir()
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (setup / name).write_text("", encoding="utf-8")
    out = tmp_path / "simulation"
    out.mkdir()
    study = types.SimpleNamespace(output_dir=tmp_path, _presenter=None)
    with pytest.raises((BackendUnavailable, dependencies.MissingBackendError)) as raised:
        pipeline.run(orchestrator=study, output_dir=out)
    record = json.loads((out / "simulation_parameters.json").read_text(encoding="utf-8"))
    if "OpenMM" in absent:
        assert raised.value.missing
        assert "OpenMM unavailable" in str(record["notes"])
    else:
        assert raised.value is refusal
        assert "No usable OpenMM platform among CUDA." in str(record["notes"])


class TestItNeverStopsARunItCannotDescribe:
    def test_no_openmm_is_not_an_error(self) -> None:
        _say_what_is_available({}, WANTED)

    def test_a_toolkit_that_will_not_enumerate_is_not_an_error(self) -> None:
        class _Broken:
            @property
            def Platform(self):
                raise RuntimeError("no")

        _say_what_is_available({"openmm": _Broken()}, WANTED)

    def test_it_runs_before_a_platform_is_chosen(self, caplog) -> None:
        """So the listing appears whether or not the selection then
        succeeds -- a run that finds nothing usable is exactly the one that
        needs it. Nothing usable here, and the listing is said all the same."""
        from fastmdxplora.simulation.runner import select_platform

        with caplog.at_level(logging.INFO), pytest.raises(BackendUnavailable):
            select_platform(_openmm(["Reference"]), requested="auto")
        assert "OpenMM platforms available: Reference" in caplog.text


def test_a_fault_of_the_run_is_its_own_whatever_is_not_installed(tmp_path, monkeypatch):
    from fastmdxplora import dependencies
    from fastmdxplora.simulation import pipeline

    def run(*args, **kwargs):
        raise RuntimeError("Particle coordinate is NaN")

    monkeypatch.setattr(runner, "run_simulation", run)
    monkeypatch.setattr(pipeline, "missing_dependencies",
                        lambda: list(dependencies.CHEMISTRY_DEPENDENCIES))
    (tmp_path / "setup").mkdir()
    for name in ("system.xml", "state.xml", "topology.pdb"):
        (tmp_path / "setup" / name).write_text("", encoding="utf-8")
    (tmp_path / "simulation").mkdir()
    with pytest.raises(RuntimeError, match="NaN"):
        pipeline.run(orchestrator=types.SimpleNamespace(output_dir=tmp_path, _presenter=None),
                     output_dir=tmp_path / "simulation")
