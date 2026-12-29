"""What differs between two studies' settings.

"Why did these two runs come out differently?" starts with what they were
asked to do, and two resolved configs are a hundred lines each. This reads
two Configs, or the folders two studies were written to, and lists the
settings in which they differ, with every phase setting either leaves out
taken at its default, so a short Config and the full one it resolves to
compare as the same study.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = ["Difference", "config_of", "differences", "settings_of"]

#: A setting one side does not have at all.
ABSENT = object()

#: Settings that say where and by what a study was written, not what it
#: asked for: two copies of one study differ in these and nothing else.
WHERE_IT_WAS_WRITTEN = frozenset({"output", "agent_model"})

#: Settings the run works out from the others (the force field's files,
#: the water model, the cutoff and the seed setup chose; step counts from
#: the lengths and the timestep, the ensemble, the files analysed) and
#: writes into the study's record as it reaches them. A record that never
#: reached them (a run stopped early, the first piece of a resumed study, a
#: trajectory analysed) holds null there: it did not ask for something
#: else, it never recorded it.
WORKED_OUT_BY_THE_RUN = frozenset({
    "setup.force_field", "setup.water_model", "setup.ligand_forcefield",
    "setup.nonbonded_cutoff_nm", "setup.use_switching_function", "setup.random_seed",
    "setup.dispersion_correction", "setup.switch_distance_nm",
    "simulation.nvt_steps", "simulation.npt_steps", "simulation.production_steps",
    "simulation.ensemble", "simulation.pressure_bar",
    "simulation.trajectory_interval_steps",
    "analysis.trajectory", "analysis.topology",
})

#: Settings that follow from others, said only where those agree: two runs
#: of different lengths differ in their step counts because they differ in
#: their lengths, which are listed (as are their timesteps).
FOLLOWS_FROM = {
    "simulation.nvt_steps": ("simulation.nvt_duration_ns", "simulation.timestep_fs"),
    "simulation.npt_steps": ("simulation.npt_duration_ns", "simulation.timestep_fs"),
    "simulation.production_steps": ("simulation.duration_ns", "simulation.timestep_fs"),
    "simulation.trajectory_interval_steps": ("simulation.duration_ns",
                                             "simulation.timestep_fs"),
}


@dataclass(frozen=True)
class Difference:
    setting: str
    first: Any
    second: Any

    @property
    def where_only(self) -> bool:
        return self.setting in WHERE_IT_WAS_WRITTEN

    @property
    def unrecorded(self) -> bool:
        """A setting the run works out, which one side never recorded."""
        return self.setting in WORKED_OUT_BY_THE_RUN and (
            _unset(self.first) != _unset(self.second))

    def as_record(self) -> dict[str, Any]:
        return {"setting": self.setting,
                "first": None if self.first is ABSENT else self.first,
                "second": None if self.second is ABSENT else self.second,
                "in_first": self.first is not ABSENT,
                "in_second": self.second is not ABSENT}


def config_of(path: str | Path) -> tuple[dict[str, Any], Path]:
    """The Config a path names: a file, or the `resolved_config.yml` a study
    wrote in its folder."""
    from fastmdxplora import record_access
    from fastmdxplora.config import ConfigError
    from fastmdxplora.config.loader import load_config_file
    from fastmdxplora.refusals import OutsideWorkspace

    # Through `record_access`: held to the study where the read is (the
    # Compare page), as pathlib elsewhere.
    where = Path(path)
    if record_access.is_dir(where):
        where = where / "resolved_config.yml"
        if not record_access.is_file(where):
            if os.path.lexists(where) and not record_access.can_read(where):
                # Refused by a read held to the study: not read, never said
                # as a study that wrote none.
                raise OutsideWorkspace(f"{where.name} was not read: it leads out of the "
                                       "study, or to a file of it that is not one of its "
                                       "results")
            raise ConfigError(f"{path} holds no resolved_config.yml: it is not a "
                              "study this software wrote, or the study never started",
                              code="environment.path.not_found")
    elif not record_access.is_file(where):
        raise ConfigError(f"no such Config or study: {path}", code="environment.path.not_found")
    return load_config_file(where), where


def settings_of(config: dict[str, Any]) -> dict[str, Any]:
    """Every setting, by its dotted name; each phase's defaults filled in."""
    from fastmdxplora.config.schema import PHASE_SCHEMAS

    flat: dict[str, Any] = {}

    def walk(prefix: str, value: Any) -> None:
        if isinstance(value, dict) and value:
            for key, inner in value.items():
                walk(f"{prefix}.{key}" if prefix else str(key), inner)
        elif isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            for index, inner in enumerate(value):
                walk(f"{prefix}[{index}]", inner)
        else:
            flat[prefix] = value

    walk("", config)
    # A path inside the study's own folder is said relative to it: two
    # studies' trajectories are each in their own folder, and that is where
    # they were written, not something they were asked to differ in.
    output = config.get("output")
    if isinstance(output, str) and output:
        root = output.rstrip("/") + "/"
        for key, value in flat.items():
            if key == "output" or not isinstance(value, str):
                continue
            if value.rstrip("/") == output.rstrip("/"):
                flat[key] = "<output>"
            elif value.startswith(root):
                flat[key] = "<output>/" + value[len(root):]
            elif value.startswith(Path(output).name + "/simulation/"):
                # Recorded under the folder's name, relative to where it ran:
                # "trpcage/simulation/production.dcd" is its own trajectory.
                flat[key] = "<output>/" + value[len(Path(output).name) + 1:]
    for phase, schema in PHASE_SCHEMAS.items():
        for field in schema.fields:
            flat.setdefault(f"{phase}.{field.name}", field.default)
    # No phases named is every phase, none excluded is none: a study that
    # wrote the list out asked for the same as one that left it out.
    from fastmdxplora.orchestrator import PHASES

    if flat.get("include_phase") is None:
        flat["include_phase"] = list(PHASES)
    if not flat.get("exclude_phase"):
        flat["exclude_phase"] = []
    return flat


def differences(first: dict[str, Any], second: dict[str, Any], *,
                ran: tuple[set[str] | None, set[str] | None] = (None, None)) -> list[Difference]:
    """The settings two Configs disagree on, in the order they appear.

    ``ran`` is the phases each study's records say it ran, where known: a
    study whose Config names fewer (Analyze again wrote `[analysis,
    report]` into a simulated study's) ran what its records say."""
    a, b = settings_of(first), settings_of(second)
    # A phase one study did not run was not asked anything of: a trajectory
    # analysed was listed against a run for its platform, its length and
    # its equilibration ("CPU | auto"). That the phases differ is said once.
    from fastmdxplora.config.schema import PHASE_SCHEMAS

    not_both = {phase for phase in PHASE_SCHEMAS
                if not (_runs(a, phase, ran[0]) and _runs(b, phase, ran[1]))}
    # Where both studies' records say what they ran, the phases each asked
    # for are its Config's and every phase it ran: a study analysed again
    # before Analyze again kept its phases says `[analysis, report]` and ran
    # all four; a run that stopped early asked for all four and reached two,
    # which is how far it got, not a setting that differs.
    known = ran[0] is not None and ran[1] is not None
    found = []
    if known:
        order = [str(phase) for phase in PHASE_SCHEMAS]
        asked = [[p for p in order if p in done or _runs(flat, p)]
                 for flat, done in ((a, ran[0]), (b, ran[1]))]
        if asked[0] != asked[1]:
            found.append(Difference("include_phase", asked[0], asked[1]))
    for setting in list(a) + [key for key in b if key not in a]:
        if setting.split(".", 1)[0] in not_both:
            continue
        if known and setting in ("include_phase", "exclude_phase"):
            continue
        left, right = a.get(setting, ABSENT), b.get(setting, ABSENT)
        if not _same(left, right):
            found.append(Difference(setting, left, right))
    alike = _stages_as_long(a, b)
    found = [d for d in found if d.setting not in alike]
    differing = {d.setting for d in found}
    return [d for d in found
            if not any(source in differing for source in FOLLOWS_FROM.get(d.setting, ()))]


def _stages_as_long(a: dict[str, Any], b: dict[str, Any]) -> set[str]:
    """The settings of each stage as long in both Configs, given in steps in
    one and in ns in the other: a run carried on by `fastmdx resume` has its
    length in ns whatever it was asked in, and was listed as differing."""
    from fastmdxplora.simulation.lengths import STAGES, steps_in
    from fastmdxplora.simulation.runner import VARIABLE_STEP_INTEGRATORS

    def steps(flat: dict[str, Any], ns_key: str, steps_key: str) -> int | None:
        if str(flat.get("simulation.integrator")).lower() in VARIABLE_STEP_INTEGRATORS:
            return None  # Its steps times its timestep is no length.
        given = flat.get(f"simulation.{steps_key}")
        length, timestep = flat.get(f"simulation.{ns_key}"), flat.get("simulation.timestep_fs")
        try:
            counted = None if length is None else steps_in(float(length), float(timestep))
            stated = None if given is None else int(given)
        except (TypeError, ValueError, ArithmeticError):
            return None
        # Both given and not alike: which one ran is not said here.
        return (stated if counted is None else counted if stated in (None, counted)
                else None)

    alike: set[str] = set()
    if a.get("simulation.timestep_fs") != b.get("simulation.timestep_fs"):
        return alike
    for _stage, ns_key, steps_key in STAGES:
        first = steps(a, ns_key, steps_key)
        if first is not None and first == steps(b, ns_key, steps_key):
            alike |= {f"simulation.{ns_key}", f"simulation.{steps_key}"}
    return alike


def _runs(flat: dict[str, Any], phase: str, ran: set[str] | None = None) -> bool:
    if ran is not None:
        return phase in ran
    included = flat.get("include_phase")
    excluded = flat.get("exclude_phase") or []
    return (not isinstance(included, list) or phase in included) and phase not in excluded


def _unset(value: Any) -> bool:
    return value is ABSENT or value is None


def _same(left: Any, right: Any) -> bool:
    """Equal as settings: 2 and 2.0 are one duration; a setting left out
    and one written as null are one setting not set."""
    if _unset(left) and _unset(right):
        return True
    if isinstance(left, bool) or isinstance(right, bool):
        # true and 1 are not one setting written two ways.
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-12, abs_tol=0.0)
    return left == right
