"""Which ensemble production runs in, asked as its own question.

`npt_steps` used to answer two: how long to equilibrate at constant
pressure, and whether there was a barostat at all. The runner gated the
barostat on `npt_steps > 0`, so the two could not be separated, and one
combination could not be expressed:

    equilibrate at constant pressure, then run production at constant
    volume

which is the right way to do an NVT production run. The density has to be
learned from a barostat before the box is fixed at it -- this package's
own explain text says so -- and with one setting doing both jobs, asking
for it was impossible. `npt_steps: N` gave NPT production. `npt_steps: 0`
gave NVT at whatever density solvation happened to produce, which the same
explain text calls "the one option nobody intends".

It also made segmentation wrong. A resumed segment wants no equilibration
and the barostat the study runs under; zeroing `npt_steps` to skip the
first silently removed the second, so a joined trajectory held NPT and NVT
stretches with nothing able to tell.

So `ensemble` is its own setting, and `npt_steps` means only how long to
equilibrate.

**Nothing already written changes meaning.** With `ensemble` absent the
answer is inferred exactly as the runner used to decide it, so a config
saying `npt_steps: 0` is still an NVT run and one saying nothing is still
NPT. What changes is that the answer is now recorded rather than implied,
and that it can be stated when the inference is not what somebody wants.
"""

from __future__ import annotations

from typing import Any

__all__ = ["NPT", "NVT", "ENSEMBLES", "resolve_ensemble", "recorded_ensemble",
           "describe_choice", "WITHOUT_A_THERMOSTAT", "holds_no_temperature"]

NPT = "npt"
NVT = "nvt"
ENSEMBLES = (NPT, NVT)

#: The integrators with no thermostat. Every stage a run has holds a
#: temperature (the NVT stage, NPT, and production in either ensemble), and
#: nothing else in the system keeps one, so with these each of them is
#: constant-energy dynamics instead: a "300 K" run from a minimised structure
#: settles near 175 K as the kinetic energy it starts with fills the
#: potential, and a Monte Carlo barostat over it samples no defined ensemble.
WITHOUT_A_THERMOSTAT = ("verlet", "variable_verlet")


def holds_no_temperature(integrator: Any, friction_per_ps: Any) -> bool:
    """Whether a run's integrator held no temperature: one with no
    thermostat, or a Langevin one at a friction of 0, which is the same
    dynamics. Neither starts now; a record from before each was refused is
    read with this."""
    if str(integrator or "").lower() in WITHOUT_A_THERMOSTAT:
        return True
    return (isinstance(friction_per_ps, (int, float))
            and not isinstance(friction_per_ps, bool) and friction_per_ps == 0)


def resolve_ensemble(simulation: dict[str, Any] | None) -> str:
    """Which ensemble production runs in.

    Stated wins. Absent, the old rule applies: a positive NPT stage means
    a barostat that production inherits, and a zero one means constant
    volume. That is what the runner did before this setting existed, so
    every config already written keeps its meaning.
    """
    block = simulation or {}
    stated = str(block.get("ensemble") or "").lower()
    if stated in ENSEMBLES:
        return stated
    return NPT if _npt_stage_steps(block) > 0 else NVT


def recorded_ensemble(record: dict[str, Any] | None) -> str:
    """Which ensemble a run's production ran in, from its simulation record.

    The runner records its answer under ``resolved``. A record written
    before it did is answered by the resolver, over the parameters the run
    was handed and the NPT stage the runner recorded -- the two things the
    runner decided from -- so the answer is still the runner's. Asked of
    the parameters' ``npt_steps`` alone, a default study reads as NVT,
    because the default stage is left unset there.
    """
    record = record or {}
    resolved = record.get("resolved")
    resolved = resolved if isinstance(resolved, dict) else {}
    ran = str(resolved.get("ensemble") or "").lower()
    if ran in ENSEMBLES:
        return ran
    asked = record.get("parameters")
    block = dict(asked) if isinstance(asked, dict) else {}
    if resolved.get("npt_steps") is not None:
        block["npt_steps"] = resolved["npt_steps"]
    return resolve_ensemble(block)


def pressure_held(record: dict[str, Any] | None, *,
                  production_began: bool = False) -> float | None:
    """The pressure a run's barostat held, in bar, from its simulation record.

    What the runner recorded; else what was asked for, in bar or in
    atmospheres; else, for a run stopped before the runner could record it
    (`pressure_bar_used` there and empty) that is known to have begun
    production, the pressure the runner gives a study that names none. None
    where the record is from before pressures were recorded, or the run may
    never have held one.
    """
    from fastmdxplora.simulation.runner import ATM_TO_BAR, DEFAULT_PRESSURE_BAR

    record = record if isinstance(record, dict) else {}
    asked = record.get("parameters")
    asked = asked if isinstance(asked, dict) else {}
    for value, bar in ((record.get("pressure_bar_used"), 1.0),
                       (asked.get("pressure_bar"), 1.0),
                       (asked.get("pressure_atm"), ATM_TO_BAR)):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value) * bar
    return (DEFAULT_PRESSURE_BAR
            if production_began and "pressure_bar_used" in record else None)


def started_from_its_checkpoint_s_velocities(record: dict[str, Any] | None) -> bool:
    """Whether a run went on with the velocities of the checkpoint it was
    given: none are drawn unless it minimized first."""
    record = record if isinstance(record, dict) else {}
    asked = record.get("parameters")
    asked = asked if isinstance(asked, dict) else record
    return bool(asked.get("resume_from")) and asked.get("minimize") is False


def _npt_stage_steps(simulation: dict[str, Any]) -> int:
    """How long the NPT equilibration stage runs, defaults included."""
    steps = simulation.get("npt_steps")
    if steps is not None:
        return int(steps)
    # The runner's own lengths (simulation/lengths.py): the inference has to
    # match what the runner would do, and a copy that drifted would change
    # the ensemble of every study that leaves the stage lengths alone.
    from fastmdxplora.simulation.lengths import DEFAULT_NPT_NS, DEFAULT_TIMESTEP_FS, steps_in

    timestep = float(simulation.get("timestep_fs") or DEFAULT_TIMESTEP_FS)
    duration = simulation.get("npt_duration_ns")
    return steps_in(DEFAULT_NPT_NS if duration is None else duration, timestep)


def describe_choice(simulation: dict[str, Any] | None) -> str:
    """One line for the record, saying whether it was stated or inferred.

    A reader of a resolved config should be able to tell a decision
    somebody made from one the software made on their behalf. Both are
    legitimate; only one of them is theirs.
    """
    block = simulation or {}
    ensemble = resolve_ensemble(block)
    if str(block.get("ensemble") or "").lower() in ENSEMBLES:
        return f"{ensemble.upper()} production, as the config asks"
    steps = _npt_stage_steps(block)
    if ensemble == NPT:
        return (f"NPT production, inferred from an NPT stage of {steps:,} "
                "steps. Set `ensemble` to say so outright, or to ask for "
                "NVT production after a constant-pressure equilibration.")
    return ("NVT production, inferred from an NPT stage of zero steps -- "
            "so the box keeps whatever density solvation gave it. Set "
            "`ensemble: nvt` with a positive `npt_steps` to fix the box at "
            "a density a barostat found instead.")
