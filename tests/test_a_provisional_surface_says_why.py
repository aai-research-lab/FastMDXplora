"""A provisional surface says why it is: "the bias had not converged" stood
beside a refusal for another reason, and the report's own section of the
surface did not say that it was provisional."""

from __future__ import annotations

import json

import pytest

from fastmdxplora.refusals import StudyError
from fastmdxplora.remedies import remedy_for
from fastmdxplora.simulation.metad_surface import why_provisional

FILLING = ("This run does not support a free energy surface: the hills are still arriving "
           "at 0.90 kJ/mol against 1.00 at the start, so the bias is still filling the "
           "landscape.\n\nSampling for longer is the remedy for all three.")
CROSSED = ("This run does not support a free energy surface: the system crossed between the "
           "ends of the range 1 time(s), against 3 asked for.\n\nSampling for longer is "
           "the remedy for all three.")
MOVING = ("This surface is not converged: along cv1 the surface is still moving: 6.0 kJ/mol "
          "between three quarters of the hills and all of them, against 2.0 allowed.")


ONE = ("This run does not support a free energy surface: the surface has a single minimum, so "
       "there is no second state to cross to and no barrier along this coordinate.")
UNKNOWN = ("This run does not support a free energy surface: the trajectory of the collective "
           "variable was not available, so there is no way to tell.")


@pytest.mark.parametrize("record, short, reasons", [
    ({"provisional": True}, "the bias had not converged", "the bias had not converged"),
    ({"refused": FILLING}, "the bias had not converged", "the hills are still arriving at"),
    ({"refused": MOVING}, "the bias had not converged", "along cv1 the surface is still moving"),
    ({"refused": CROSSED}, "the barrier was crossed too few times", "the system crossed"),
    ({"refused": UNKNOWN}, "the variable's trajectory was not available", "the trajectory of"),
    ({"refused": ONE}, "the surface has a single minimum", "the surface has a single"),
    ({"refused": "C:/x/HILLS holds 3 biased variable(s)."}, "convergence was not judged",
     "C:/x/HILLS holds 3"),
    ({"refused": f"{CROSSED.split('.')[0]}; the surface moved 9 kJ/mol"},
     "the bias had not converged", "the system crossed")])
def test_each_reason_is_said_as_itself(record, short, reasons) -> None:
    why = why_provisional(record)
    assert why.short == short and why.reasons.startswith(reasons)
    assert "Sampling for longer" not in why.reasons and why.averages and why.quoting


@pytest.mark.parametrize("record", [{}, None, [], {"provisional": False, "refused": None}])
def test_one_that_is_not_has_none(record) -> None:
    assert why_provisional(record) is None


def _reasons_written() -> "list[str]":
    """Each reason `compute_surface` and `compute_surface_2d` can give, its
    numbers and names as `{}`."""
    import ast
    import inspect
    import textwrap

    from fastmdxplora.simulation import metad_surface

    def text(node) -> str:
        if isinstance(node, ast.JoinedStr):
            return "".join(text(part) for part in node.values)
        return str(node.value) if isinstance(node, ast.Constant) else "{}"

    found = []
    for made in (metad_surface.compute_surface, metad_surface.compute_surface_2d):
        for node in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(made)))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "append" and ast.unparse(node.func.value) == "reasons"):
                found.append(text(node.args[0]))
            if isinstance(node, ast.Dict):
                found += [text(value) for key, value in zip(node.keys, node.values)
                          if getattr(key, "value", "") == "refused"
                          and isinstance(value, (ast.JoinedStr, ast.Constant))
                          and text(value).startswith("Every hill")]
    return found


def test_every_reason_the_simulation_gives_is_of_a_kind() -> None:
    said = {reason: why_provisional({"refused": reason}).short for reason in _reasons_written()}
    assert len(said) == 13 and "convergence was not judged" not in said.values(), said
    unknown = [short for reason, short in said.items() if "trajectory of the" in reason]
    assert set(unknown) == {"the variable's trajectory was not available"}


def test_of_two_variables_one_with_a_single_minimum_is_not_the_surface() -> None:
    why = why_provisional({"refused": "This surface is not converged: along cv1 the surface has "
                           "a single minimum, so there is no second state to cross to and no "
                           "barrier along it has been sampled."})
    assert why.short == "a variable shows a single minimum" and "one state" not in why.quoting


def test_filling_and_crossed_once_says_both() -> None:
    why = why_provisional({"refused": FILLING.split(".\n")[0] + "; the system crossed 1 time(s), "
                           "against 3 needed."})
    assert "had not converged" in why.averages and "Do not quote these averages" in why.averages


def _report(root, refused) -> str:
    from fastmdxplora.report.document import _results_section

    (root / "simulation").mkdir()
    (root / "analysis" / "metad_surface").mkdir(parents=True)
    (root / "simulation" / "metadynamics_surface.json").write_text(json.dumps(
        {"refused": refused, "provisional": bool(refused)}), encoding="utf-8")
    (root / "analysis" / "analysis_manifest.json").write_text(json.dumps(
        {"plan": ["metad_surface"], "results": {"metad_surface": {"status": "ok"}}}),
        encoding="utf-8")
    return _results_section(root)


def test_the_report_says_the_surface_is_provisional(tmp_path) -> None:
    said = _report(tmp_path, CROSSED)
    assert "**This surface is provisional:** the system crossed between the ends" in said
    assert "Do not quote a barrier height" in said


def test_a_long_reason_is_said_whole_in_the_report(tmp_path) -> None:
    said = _report(tmp_path, CROSSED.split(".")[0] + "; " + "and so on " * 150 + "to its end.")
    assert "to its end" in said


def test_the_report_says_nothing_of_one_that_is_not(tmp_path) -> None:
    assert "provisional" not in _report(tmp_path, None)


def test_the_averages_say_it_too(tmp_path) -> None:
    from fastmdxplora.analysis.reweighted_averages import why_averages_are_provisional
    from fastmdxplora.report.reweighted import reweighted_section

    record = {"applies": True, "effective_sample_size": 900.0, "n_frames": 1000,
              "converged": False, "quantities": []}
    assert why_averages_are_provisional(record)["short"] == "the bias had not converged"
    assert "had not converged when the run ended" in reweighted_section(tmp_path, record)
    why = why_provisional({"refused": CROSSED})
    record["why_provisional"] = {"short": why.short, "averages": why.averages}
    said = reweighted_section(tmp_path, record)
    assert "Do not quote these averages as results" in said and "not converged" not in said
    record["warnings"] = [why.averages]
    said = reweighted_section(tmp_path, record)
    assert "provisional: the barrier was crossed too few times" in said
    assert said.count("Do not quote these averages") == 1


def test_the_remedy_names_the_setting_and_not_the_checkpoint(tmp_path) -> None:
    """As the check of a checkpoint raises them: its details were a block
    inside the details, which no reader of a refusal looks into."""
    from fastmdxplora.simulation.runner import CHECKPOINT_SIDECAR_SUFFIX, check_continuation

    checkpoint = tmp_path / "prod.chk"
    checkpoint.write_bytes(b"x")
    (tmp_path / ("prod.chk" + CHECKPOINT_SIDECAR_SUFFIX)).write_text(json.dumps(
        {"stage": "production", "ensemble": "npt", "timestep_fs": 2.0}), encoding="utf-8")

    def refused(**asked):
        with pytest.raises(StudyError) as caught:
            check_continuation(checkpoint, **{"minimize": False, "nvt_steps": 0,
                                              "npt_steps": 0, "timestep_fs": 2.0, **asked})
        assert caught.value.refusal.details["path"] == str(checkpoint)
        return remedy_for(caught.value.refusal)

    found = refused()
    assert found.settings == ("simulation.ensemble",)
    assert "Set `simulation.ensemble: npt`" in found.fix and str(checkpoint) not in found.fix
    assert "Set `simulation.timestep_fs: 2.0`" in refused(timestep_fs=4.0).fix
    again = refused(nvt_steps=500, minimize=True).fix
    assert "`simulation.nvt_steps: 0`" in again and "`simulation.ensemble: npt`" in again
    # What it says is accepted.
    assert check_continuation(checkpoint, minimize=False, nvt_steps=0, npt_steps=0,
                              timestep_fs=2.0, ensemble="npt")


def test_a_friction_of_0_is_told_the_range() -> None:
    from fastmdxplora.simulation.runner import check_integrator

    with pytest.raises(StudyError) as caught:
        check_integrator("langevin_middle", temperature_K=300, friction_per_ps=0, timestep_fs=2)
    found = remedy_for(caught.value.refusal)
    assert "above 0; the default is 1." in found.fix
    assert found.settings == ("simulation.friction_per_ps",)
