"""What would fix a refusal, and what the fix costs here.

A study that stops says why, and until now that was where it ended. The
person, or the Agent answering for them, then had to work out three further
things the software already knew: what to change, the command that runs the
change, and how long that takes on this machine. A stopped run is carried on
by `fastmdx resume`; an umbrella window that sampled too little is run again,
longer, with `--rerun-window`; a setting the schema refused has a complete
set of values it would take. And the study has measured its own speed, so
the price of each is arithmetic rather than a guess.

What a remedy may say is bounded by the registry, as every refusal is (see
:mod:`fastmdxplora.refusals`):

- ``permitted_values``: the setting and the values it takes;
- ``field_only``: the setting to change, never a value for it;
- ``action``: the exact step, where the refusal records one;
- ``nothing``: that the decision is the person's, and where a decision of
  that kind is recorded. Never what it should be.

The price is production, in nanoseconds, and the wall time that takes at
the speed this study ran (its own `cost.json`). That speed includes
minimisation and equilibration, so the time errs long. Where no speed was
ever measured here, no time is given: a figure from somewhere else would be
a guess with this study's name on it.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from fastmdxplora import record_access
from fastmdxplora.refusals import Disclosure, OutsideWorkspace, Refusal, code_for, known

__all__ = ["Price", "Remedy", "remedies_of", "remedy_for", "windows_again"]

#: The command that carries a study on from where it stopped.
RESUME = "fastmdx resume"

#: Where the person's decision is recorded, for refusals whose answer only
#: the person has. These name the place, never the answer: the registry
#: marks these codes ``nothing``, and a value suggested here would be the
#: software claiming chemistry it does not know. The sets are the ones each
#: refusal's own message already offers.
DECIDED_IN: dict[str, tuple[str, ...]] = {
    "setup.chemistry.protonation_undetermined": (
        "setup.ligand", "setup.ph", "setup.heterogens"),
    "setup.chemistry.charge_undetermined": ("setup.ligand_net_charge", "setup.ligand"),
    "setup.structure.residue_state_unmatched": ("setup.residue_states",),
    "setup.structure.mutation_mismatch": ("setup.mutations", "setup.mutation_chain"),
}

#: The setting a ``field_only`` or ``permitted_values`` refusal is about,
#: where its record does not name one itself.
SETTINGS: dict[str, tuple[str, ...]] = {
    "setup.chemistry.charge_contradicted": ("setup.ligand_net_charge", "setup.ligand"),
    "setup.structure.chain_unknown": ("setup.chains", "setup.mutation_chain"),
    "setup.structure.mutation_unparseable": ("setup.mutations",),
    "setup.structure.residue_state_unparseable": ("setup.residue_states",),
    "setup.structure.residue_state_not_permitted": ("setup.residue_states",),
    "setup.ligand.multiple_molecules": ("setup.ligand",),
    "setup.ligand.pose_unavailable": ("setup.ligand_pose",),
    "setup.ligand.place_unsaid": ("setup.ligand_name", "setup.ligand_pose"),
    "setup.ligand.chemistry_needed": ("setup.ligand", "setup.ligand_name"),
    "setup.ligand.clash": ("setup.ligand", "setup.ligand_clash_threshold_nm",
                           "setup.check_ligand_clashes"),
    "setup.forcefield.unknown": ("setup.forcefield",),
    "setup.forcefield.incompatible": ("setup.forcefield",),
    "setup.membrane.no_belt": ("setup.membrane",),
    "setup.membrane.orientation_unchecked": ("setup.membrane",),
    "setup.membrane.lipid_unparameterized": ("setup.membrane",),
    "setup.membrane.packing_failed": ("setup.random_seed", "setup.membrane",
                                      "setup.membrane_orient"),
    "environment.budget.absent": ("budget_hours",),
    "environment.budget.exhausted": ("budget_hours",),
}

#: What a retryable refusal waits for before `fastmdx resume` can succeed,
#: said of one run or of several.
_RETRY_AFTER = {
    "simulation.run.stopped": ("Carry it on from where it stopped.",
                               "Carry them on from where they stopped."),
    "simulation.run.interrupted": ("Carry it on from its last checkpoint.",
                                   "Carry them on from their last checkpoints."),
    "environment.service": ("Once the service answers again, carry it on.",
                            "Once the service answers again, carry them on."),
}
_RETRY_OTHERWISE = ("Once what stopped it has cleared, carry it on.",
                    "Once what stopped them has cleared, carry them on.")


@dataclass(frozen=True)
class Price:
    """What a fix runs, and how long that takes at this study's speed."""

    #: Production the fix runs, across every run it touches.
    production_ns: float
    #: Equilibration it runs too, in all, where it starts runs again from
    #: the top.
    equilibration_ns: float = 0.0
    #: How many runs the production is spread over.
    runs: int = 1
    #: Wall time one after another at this study's own speed, or None
    #: where no speed was measured here.
    seconds: float | None = None
    #: Where that speed was measured ("CUDA", "CPU").
    platform: str = ""
    #: Whether the production is a floor rather than an estimate.
    lower_bound: bool = False

    def as_text(self) -> str:
        if self.production_ns <= 0 and self.equilibration_ns <= 0:
            # A floor of nothing (its stopping rule's rounds to come) is not
            # "no simulation": the rounds extend the runs.
            return ("only what its stopping rule's rounds run" if self.lower_bound
                    else "no simulation")
        amount = f"{'at least ' if self.lower_bound else ''}{_ns(self.production_ns)} of production"
        if self.equilibration_ns > 0:
            amount += f" and {_ns(self.equilibration_ns)} of equilibration"
        if self.runs > 1:
            amount += f" across {self.runs} runs"
        if self.seconds is None:
            return amount + "; no speed has been measured here, so no time is given"
        where = f" on {self.platform}" if self.platform else ""
        together = " one after another" if self.runs > 1 else ""
        return (f"{amount}; at this study's own speed{where}, "
                f"about {_duration(self.seconds)}{together}")

    def as_record(self) -> dict[str, Any]:
        return {"production_ns": self.production_ns,
                "equilibration_ns": self.equilibration_ns, "runs": self.runs,
                "seconds": self.seconds, "platform": self.platform,
                "lower_bound": self.lower_bound}


@dataclass(frozen=True)
class Remedy:
    """A refusal, what would fix it, and what that costs."""

    #: The refusal answered, as the registry names it.
    code: str
    #: What it is about: "the study", a run, some windows.
    where: str
    #: The refusal, in its own first sentence.
    why: str
    #: What to do, in a sentence or two.
    fix: str
    #: The settings the fix changes. Values only where `permitted` gives them.
    settings: tuple[str, ...] = ()
    #: The complete set a setting takes, where the registry allows it.
    permitted: tuple[Any, ...] | None = None
    #: The one of `permitted` nearest what was given, where there is one:
    #: a spelling, offered, never applied.
    suggestion: Any = None
    #: A command that does it, ready to run.
    command: str = ""
    #: The same command as the arguments after `fastmdx`, where it is one
    #: this software runs: what the GUI runs when the person says to.
    #: Empty for anything else, an install command included, which is never
    #: run for the person.
    argv: tuple[str, ...] = ()
    #: A config that does it, where one does.
    config: dict[str, Any] | None = None
    #: Whether only the person can decide it.
    decision: bool = False
    price: Price | None = None
    #: The runs or windows it covers, by name.
    covers: tuple[str, ...] = field(default_factory=tuple)
    #: Where ``argv`` is run from, where it is the person's own command
    #: line, its paths as typed (`agent.staged.stopped_before_its_price`):
    #: "" for the GUI's own folder.
    cwd: str = ""
    #: Why ``argv`` is not run, where it would not run into this study: the
    #: folder it is run from is gone, or the study was moved or renamed
    #: since. "" where nothing stands in its way.
    refused: str = ""

    def as_text(self, *, with_config: bool = True) -> str:
        text = f"{self.where}: {self.why} Fix: {self.fix}"
        if self.refused:
            # Not the thing to run: the refusal first, then what was typed.
            text += f" {self.refused}"
            if self.command:
                text += f" It was typed{self._typed_in(True)} as `{self.command}`."
        elif self.command:
            text += (f" Run, in `{self.cwd}`: `{self.command}`." if self.cwd
                     else f" Run: `{self.command}`.")
        if self.price is not None:
            text += f" Costs {self.price.as_text()}."
        if with_config and self.config:
            import yaml

            block = yaml.safe_dump(self.config, sort_keys=False,
                                   default_flow_style=None).strip()
            text += f"\n```yaml\n{block}\n```"
        return text

    def as_lines(self) -> list[str]:
        """For the console: the refusal, then what fixes it and its price."""
        lines = [f"{self.where}: {self.why}", f"  Fix: {self.fix}"]
        if self.refused:
            # Not the thing to run: the refusal first, then what was typed.
            lines.append(f"  {self.refused}")
            if self.command:
                lines.append(f"  It was typed{self._typed_in(False)} as: {self.command}")
        elif self.command:
            lines.append(f"  Run, in {self.cwd}: {self.command}" if self.cwd
                         else f"  Run: {self.command}")
        if self.price is not None:
            lines.append(f"  Costs {self.price.as_text()}.")
        return lines

    def _typed_in(self, quoted: bool) -> str:
        if not self.cwd:
            return ""
        return f", in `{self.cwd}`," if quoted else f", in {self.cwd},"

    def as_record(self) -> dict[str, Any]:
        return {"code": self.code, "where": self.where, "why": self.why,
                "fix": self.fix, "settings": list(self.settings),
                "permitted": list(self.permitted) if self.permitted is not None else None,
                "suggestion": self.suggestion,
                "command": self.command, "argv": list(self.argv), "config": self.config,
                "decision": self.decision, "covers": list(self.covers),
                "price": self.price.as_record() if self.price else None,
                "cwd": self.cwd, "refused": self.refused}


# ---------------------------------------------------------------------------
# One refusal
# ---------------------------------------------------------------------------
#: Refusals of a key rather than of a value: their permitted list is of keys.
_KEY_NOT_KNOWN = frozenset({"config.option.unknown"})


def _whose_keys(found: Refusal) -> str:
    context = found.details.get("context")
    if isinstance(context, str) and re.fullmatch(r"[a-z_]+", context):
        return f"`{context}` settings"
    return "top-level keys" if context == "top-level" else "keys allowed there"


def remedy_for(refusal: Refusal | dict[str, Any] | None, *,
               study: str | Path | None = None, where: str = "the study",
               price: bool = True) -> Remedy:
    """What would fix one refusal, within what the registry lets be said.

    ``study`` is the folder the refusal was recorded in. With it, the fix
    is priced: a run started again from the top costs its whole plan, a
    stopped one what remains of it. ``price=False`` leaves the returned
    remedy unpriced. For a retryable refusal it also skips the cost-record
    lookups, while still checking whether the run wrote a checkpoint.
    """
    found = _as_refusal(refusal)
    root = Path(study).expanduser().resolve() if study else None
    spec = code_for(found.code)
    why = _first_sentence(found.message) or spec.summary
    if spec.retryable:
        # The whole message, not its first sentence, says whether there is
        # a checkpoint: "Stopped here in NVT equilibration, as asked." is
        # followed by "It had not reached production, so it wrote no
        # checkpoint", and the Problems list said it again in the fix.
        remedy = _resume(found.code, why, where, [root] if root else [], root, price=price,
                         reason=found.message)
        return _or_from_files(remedy, [found])
    if found.code.startswith("analysis.sampling.") and root is not None:
        asked = _longer(found.code, why, where, root, price=price)
        if asked is not None:
            return asked

    settings: tuple[str, ...] = ()
    permitted = None
    suggestion = None
    command = ""
    decision = False
    if spec.disclosure == Disclosure.PERMITTED_VALUES:
        settings = _named(found) or SETTINGS.get(found.code, ())
        permitted = found.permitted
        near = found.details.get("suggestion")
        suggestion = near if permitted and near in permitted else None
        if found.code in _KEY_NOT_KNOWN and settings:
            # The refusal is of the key, so its fix renames the key; the
            # permitted list is of keys. "Set `simulation.temprature_K` to
            # one of: agent, barostat_frequency, ..." asked for a key's
            # value to be a key name.
            fix = (f"Rename `{settings[0]}` to `{near}`." if near and near in (permitted or ())
                   else f"Use one of the {_whose_keys(found)}: "
                        f"{', '.join(map(str, permitted or ()))}.")
            # Another program's name: its meaning here goes with the fix,
            # the unit above all (`dt: 0.002` renamed alone is 0.002 fs).
            from fastmdxplora.config.loader import meant_elsewhere, unit_to_say

            option = str(found.details.get("option") or "")
            context = str(found.details.get("context") or "")
            offered = set(map(str, permitted or ()))
            if context == "sweep" and "." in option:
                # A sweep's axis names its block, and offers whole names.
                context, option = option.split(".", 1)
                offered = {name.split(".", 1)[-1] for name in offered}
            meant = meant_elsewhere(option, offered, context)
            if meant and context in ("setup", "simulation") and "." not in meant[0] \
                    and found.details.get("context") == "sweep":
                meant = (f"{context}.{meant[0]}", meant[1])
            if meant:
                if meant[0] not in (permitted or ()):
                    fix = f"Move it to `{meant[0]}`."
                fix = fix[:-1] + f": it is {meant[1]}."
            elif (near and near in (permitted or ())
                    and context.split()[-1:] in (["setup"], ["simulation"])
                    and unit_to_say(near, option)):
                fix = fix[:-1] + f": it is {unit_to_say(near, option)}."
        elif permitted and settings:
            fix = f"Set `{settings[0]}` to one of: {', '.join(map(str, permitted))}."
            if not near:
                # Listed alone, `charmm36` read as the answer to `charmm36m`.
                from fastmdxplora.config.loader import why_not_offered

                fix += why_not_offered(str(found.details.get("option") or "").split(".")[-1],
                                       str(found.details.get("given") or ""))
        elif permitted:
            fix = f"Use one of: {', '.join(map(str, permitted))}."
        else:
            # Nothing listed (a selection that does not parse): said as a
            # field the person chooses, not "the values the refusal lists".
            fix = (f"Change {_either(settings)}. The value is yours to choose; "
                   "the refusal says what it has to satisfy."
                   if settings else "Change what the refusal names.")
    elif spec.disclosure == Disclosure.FIELD_ONLY:
        settings = _named(found) or SETTINGS.get(found.code, ())
        fix = (f"Change {_either(settings)}. The value is yours to choose; "
               "the refusal says what it has to satisfy."
               if settings else "Change what the refusal names.")
        if settings == ("simulation.friction_per_ps",) and found.details.get("given") == 0:
            # The schema's range and default, not a value chosen for them.
            fix = "Set `simulation.friction_per_ps` above 0; the default is 1."
        held = found.details.get("structure_ligands")
        if (found.code == "setup.ligand.place_unsaid" and settings == ("setup.ligand_name",)
                and isinstance(held, (list, tuple)) and held):
            # The structure's own names, as the refusal gives them; which of
            # the two is meant stays the person's to say.
            names = list(dict.fromkeys(map(str, held)))
            names = [name for name in names if re.search(
                rf"the structure's {re.escape(name)}\b", found.message)] or names
            settings = ("setup.ligand_name", "setup.ligand_pose")
            fix = (f"If it is the structure's {names[0]}, set `setup.ligand_name: {names[0]}`, "
                   "and it is placed where the structure has it." if len(names) == 1 else
                   "If it is one the structure holds, set `setup.ligand_name` to its name "
                   f"there ({', '.join(names)}), and it is placed where the structure has it.")
            fix += (" To simulate it at its file's own coordinates, set "
                    "`setup.ligand_pose: file`.")
        needed = found.details.get("components")
        if (found.code == "setup.ligand.chemistry_needed"
                and isinstance(needed, (list, tuple)) and needed):
            settings, fix = _files_for(
                list(dict.fromkeys(map(str, needed))), found.details.get("copies"))
    elif found.code == "simulation.resume.ensemble_differs" and found.details.get("written"):
        # Its `path` is the checkpoint, which has nothing to correct.
        settings = ("simulation.ensemble",)
        written, resolved = (str(found.details.get(key)) for key in ("written", "resolved"))
        fix = (f"Set `simulation.ensemble: {written}` to carry the run on as it was, or "
               f"`{resolved}` if {resolved.upper()} is what is meant.")
    elif found.code == "simulation.resume.would_reequilibrate":
        settings = ("simulation.minimize", "simulation.nvt_steps", "simulation.npt_steps",
                    "simulation.ensemble", "simulation.resume_from")
        written = found.details.get("written")
        fix = ("Set `simulation.minimize: false`, `simulation.nvt_steps: 0`, "
               "`simulation.npt_steps: 0` and `simulation.ensemble"
               + (f": {written}`" if written else "` to the ensemble the run had")
               + ", or name the study's folder in "
               "`simulation.resume_from`, which does this and joins the pieces.")
    elif found.code == "simulation.resume.timestep_differs" \
            and found.details.get("written_fs"):
        settings = ("simulation.timestep_fs",)
        fix = (f"Set `simulation.timestep_fs: {found.details['written_fs']}`, the timestep "
               "the checkpoint was written with.")
    elif spec.disclosure == Disclosure.ACTION:
        command = str(found.details.get("install_command") or "")
        path = found.details.get("path")
        if command:
            fix = "Install what it needs."
        elif path:
            fix = f"Correct the file it names, {path}, as the refusal says."
        else:
            # The step itself where the refusal gives it as one: the terminal
            # and the Overview show only the refusal's first sentence.
            fix = str(found.details.get("step") or "Take the step the refusal names.")
            if found.code == "environment.path.not_found":
                # A setting of the study's own, which the form can show; one
                # of a system's or a sweep's is named in the words.
                settings = tuple(name for name in _named(found)
                                 if re.fullmatch(r"[a-z_]+\.[a-z_]+", name)
                                 and not name.startswith("sweep."))
    else:
        decision = True
        settings = DECIDED_IN.get(found.code, ())
        fix = ("The software does not know the answer here, so it suggests "
               "nothing; the choice is yours.")
        if found.code == "simulation.run.unstable":
            # Said beside the run's own diagnosis, which lists what may
            # help: "suggests nothing" under "the remedies below" read as
            # two answers to one question.
            fix = ("The software cannot tell which cause it was, so it chooses none "
                   "for you: what the failed state points at, and what may help, is "
                   "in the run's health below. The choice is yours.")
        if settings:
            fix += f" A choice of this kind is recorded in {_either(settings)}."
    cost, unpriced = _priced(lambda: _from_the_top(root, spec), root) \
        if root is not None and price else (None, "")
    fix += unpriced
    return Remedy(code=found.code, where=where, why=why, fix=fix,
                  settings=tuple(settings), permitted=permitted, suggestion=suggestion,
                  command=command, decision=decision, price=cost)


def _as_refusal(refusal: Refusal | dict[str, Any] | None) -> Refusal:
    if isinstance(refusal, Refusal):
        return refusal if known(refusal.code) else Refusal("unclassified", refusal.message)
    record = dict(refusal or {})
    if not known(str(record.get("code") or "")):
        record["code"] = "unclassified"
    return Refusal.from_record(record)


def _named(found: Refusal) -> tuple[str, ...]:
    """The settings a refusal's own record names, as dotted paths."""
    context = found.details.get("context")
    names: list[str] = []
    for key in ("option", "options"):
        value = found.details.get(key)
        for item in value if isinstance(value, (list, tuple)) else [value]:
            if isinstance(item, str) and item:
                names.append(_dotted(item, context))
    return tuple(dict.fromkeys(names))


def _dotted(name: str, context: Any) -> str:
    if "." in name or not isinstance(context, str):
        return name
    if not re.fullmatch(r"[a-z_][a-z0-9_.]*", context):
        return name
    return f"{context}.{name}"


# ---------------------------------------------------------------------------
# A study, from its records
# ---------------------------------------------------------------------------
def remedies_of(study: str | Path) -> list[Remedy]:
    """What would fix each thing that stopped this study, from its records.

    Empty for a study that finished with nothing refused, and for one still
    running: a run in progress has not refused anything yet. Stopped runs
    come first, as one command for all of them, since `fastmdx resume`
    carries a whole study on at once.
    """
    root = Path(study).expanduser().resolve()
    from fastmdxplora.gui.telemetry import _study_of
    from fastmdxplora.simulation.resume import (_still_running, another_host_said,
                                                being_carried_on)

    try:
        # A study carried on keeps the record of its process in the piece
        # being run: it was offered to be carried on again while it was.
        # Going too while it or a run of it is held, or goes on another
        # machine (`being_carried_on`).
        owner = _study_of(root)
        if _still_running(root) or any(_still_running(piece)
                                       for piece in sorted(root.glob("segment-*"))
                                       if piece.is_dir()) or being_carried_on(owner):
            return []
    except Exception:  # noqa: BLE001 - a record, not a verdict
        owner = root
    try:
        found = _from_its_records(root)
    except OutsideWorkspace as refusal:
        # A record that says what stopped the study, refused by a held read
        # (`record_access`): not read, and nothing of it said. Not a study
        # with no such record either, which reads as stopped another way.
        return [_unread(refusal, root, "the study")]
    from fastmdxplora.simulation.stopping import rule_owed

    # Its runs ended well and its stopping rule was never applied to them:
    # `fastmdx resume` applies it (`stopping.rule_owed`). Where a resume
    # carried it on since an earlier stop and ended, the rule's sentence is
    # the reason, not the stop that resume carried on from.
    owed = rule_owed(root)
    if owed is None and not found:
        from fastmdxplora.simulation.stopping import round_ended

        # A round cut (in its join, say) gives its resume as the rule's
        # card does (`stopping.round_ended`).
        ended = round_ended(root)
        owed = ended if ended is not None and ended.state == "interrupted" else None
    if owed is not None and (not found or owed.state == "interrupted"):
        found = [Remedy(code=STOPPED_REFUSAL if owed.state == "stopped"
                        else INTERRUPTED_CODE, where="the study", why=owed.said,
                        fix=owed.carry_on_on_a_page, command=" ".join(owed.argv),
                        argv=owed.argv[1:])]
    from fastmdxplora.agent.staged import stopped_before_its_price

    again = stopped_before_its_price(root)
    if again is not None:
        # A study with a budget stopped in its setup stage: a resume of it
        # ran setup alone and read it finished.
        typed = tuple(str(word) for word in again.get("argv") or ())
        cwd = str(again.get("cwd") or "") if typed else ""
        # Run where a page watches it: a dashboard of its own (`--dashboard`)
        # waited, once the study ended, for a Ctrl-C the GUI's Run cannot give.
        # Checked as it is run: read as typed, a `~` its dashboard expanded
        # was taken for the study's folder, and the Run went into `./~`.
        argv = _as_run_again(typed, cwd)
        again_said = dict(fix="Run the study again, its setup first: it stopped before "
                              "its simulation began, so only its setup is recorded.",
                          command="fastmdx " + shlex.join(argv) if argv else "",
                          argv=argv, cwd=cwd, refused=_why_not_run_into(root, argv, cwd),
                          price=None)
        found = [replace(remedy, **again_said)
                 if remedy.argv[:1] == ("resume",) or remedy.command.startswith("fastmdx resume")
                 else remedy for remedy in found] or [
            # Stopped as its runs' setup ended, each run "ok": nothing else
            # says it stopped.
            Remedy(code=STOPPED_REFUSAL, where="the study",
                   why="It was stopped when asked as its setup ended.", **again_said)]
    try:
        elsewhere = another_host_said(owner)
    except Exception:  # noqa: BLE001 - its fixes as they are
        elsewhere = ""
    if elsewhere:
        # Its process was another machine's, not seen to end from here: the
        # person's to run, once it has ended there, never run from here, and
        # said why.
        from fastmdxplora.simulation.stopping import _where_its_process_was

        where = _where_its_process_was(owner).strip()
        found = [replace(remedy, decision=True,
                         why=remedy.why if where in remedy.why else f"{remedy.why} {where}")
                 for remedy in found]
    return found


def _output_named(argv: tuple[str, ...]) -> str | None:
    """The folder a command line names with `--output` (as argparse reads
    it, `--output=DIR` and a prefix such as `--out` too), or None."""
    named = None
    for at, word in enumerate(argv):
        flag, equals, value = word.partition("=")
        if len(flag) >= 4 and "--output".startswith(flag):
            named = value if equals else (argv[at + 1] if at + 1 < len(argv) else None)
    return named


#: explore's dashboard flags, and whether each takes a value.
_DASHBOARD_FLAGS = {"--dashboard": False, "--live-dashboard": False,
                    "--dashboard-stop-on-complete": False, "--dashboard-open-browser": False,
                    "--dashboard-host": True, "--dashboard-port": True,
                    "--dashboard-refresh-seconds": True, "--dashboard-frame-interval": True,
                    "--dashboard-ligand-resname": True,
                    "--dashboard-binding-pocket-cutoff-A": True,
                    "--dashboard-max-playback-frames": True}


def _dashboard_flag(word: str) -> str | None:
    """The dashboard flag ``word`` names (whole, or a prefix argparse takes
    as only that flag), or None."""
    flag = word.partition("=")[0]
    if flag in _DASHBOARD_FLAGS:
        return flag
    if not flag.startswith(("--da", "--l")):
        return None
    named = [name for name in _DASHBOARD_FLAGS if name.startswith(flag)]
    return named[0] if len(named) == 1 else None


def _without_a_dashboard(argv: tuple[str, ...]) -> tuple[str, ...]:
    """``argv`` with explore's dashboard flags (and their values) left out."""
    left: list[str] = []
    words = iter(argv)
    for word in words:
        flag = _dashboard_flag(word)
        if flag is None:
            left.append(word)
        elif _DASHBOARD_FLAGS[flag] and "=" not in word:
            next(words, None)
    return tuple(left)


def _as_run_again(typed: tuple[str, ...], cwd: str) -> tuple[str, ...]:
    """The line typed, as its fix runs it: its dashboard flags left out.
    Where it had a dashboard, explore put the study in its `--output` (or
    its config's `output`) with `~` expanded and made whole
    (`cli.main._resolve_dashboard_output_dir`); with none, explore expands
    nothing, so that folder is named in full."""
    argv = _without_a_dashboard(typed)
    if not any(_dashboard_flag(word) in ("--dashboard", "--live-dashboard") for word in typed):
        return argv
    named = _output_named(argv) or _output_of_its_config(argv, cwd)
    if named is None:
        return argv
    folder = Path(named).expanduser()
    if not folder.is_absolute():
        if not cwd:
            return argv
        folder = Path(cwd) / folder
    left: list[str] = []
    words = iter(argv)
    for word in words:
        flag, equals, _value = word.partition("=")
        if len(flag) >= 4 and "--output".startswith(flag):
            if not equals:
                next(words, None)
            continue
        left.append(word)
    return (*left, "--output", str(folder.resolve()))


def _config_named(argv: tuple[str, ...]) -> str | None:
    """The config file a command line names (`-c`, `-config`, `--config`,
    with `=` too), or None."""
    named = None
    for at, word in enumerate(argv):
        flag, equals, value = word.partition("=")
        if flag in ("-c", "-config", "--config"):
            named = value if equals else (argv[at + 1] if at + 1 < len(argv) else None)
        elif word.startswith("-c") and not word.startswith("-config") and len(word) > 2:
            named = word[2:]
    return named


def _output_of_its_config(argv: tuple[str, ...], cwd: str) -> str | None:
    """The `output` the command line's config names, read from ``cwd`` as
    explore reads it, or None where it names none or cannot be read."""
    import yaml

    named = _config_named(argv)
    if not named:
        return None
    path = Path(named)
    if not path.is_absolute():
        if not cwd:
            return None
        path = Path(cwd) / path
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    output = data.get("output") if isinstance(data, dict) else None
    return str(output) if output else None


def _why_not_run_into(root: Path, argv: tuple[str, ...], cwd: str) -> str:
    """Why the command that runs a study again, its setup first, is not run
    for the study at ``root``: the folder it is run from is gone, or its
    `--output`, read from there, is not this study (moved or renamed since
    it stopped), which it would run into a new folder or another study.
    "" where neither."""
    if not argv:
        return ""
    if cwd and not Path(cwd).is_dir():
        return (f"It is run from {cwd}, where it was first run, and that folder is not "
                "there now, so it is not run from here. Run it again from a folder where "
                "its config is, with `--output` naming the study where it is now.")
    named = _output_named(argv)
    if named is None:
        # Saved before its folder was named on the line (an earlier build):
        # its config's `output`, where it gives one.
        named = _output_of_its_config(argv, cwd)
    if named is None and not cwd:
        # Saved with no folder it was typed in: nothing to read it from.
        return ""
    if named is None:
        return ("It names no folder for the study, so it would run one elsewhere, and it "
                "is not run from here. Run it again with `--output` naming the study where "
                "it is now.")
    # As the budget path reads it, with no dashboard in the line run
    # (`_as_run_again`): `~` not expanded after `--output=`.
    output = Path(named)
    if not output.is_absolute():
        if not cwd:
            return ""
        output = Path(cwd) / output
    try:
        same = output.resolve() == root.resolve()
    except (OSError, RuntimeError):
        same = False
    if same:
        return ""
    return (f"It runs into {output}, and this study is at {root}: it was moved or renamed "
            "since it stopped, so it is not run from here. Run it again with `--output` "
            "naming the study where it is now.")


def _unread(refusal: OSError, root: Path, where: str) -> Remedy:
    """For a record a held read refused (`record_access`) that says what
    stopped ``where``: that it was not read, and no fix from it."""
    return Remedy(code=OutsideWorkspace.default_code, where=where,
                  why=_not_read(refusal, root),
                  fix=f"What would fix it is not given: what stopped {where} is said "
                      "in that record.")


def _from_its_records(root: Path) -> list[Remedy]:
    """`remedies_of` the resolved study ``root`` not running, from its
    batch manifest, its record of how it stands and its Manifest."""
    batch = _read(root / "batch_manifest.json")
    if isinstance(batch, dict):
        return _of_a_batch(root, batch)
    interrupted = _interrupted(root)
    if interrupted is not None:
        # Its record still says it is going: any Manifest is an earlier
        # run's, and says nothing of this one.
        return [interrupted]
    if any(root.glob("segment-*")):
        # Stopped again while carried on: the study's Manifest still says
        # the first stop (its step, its figures); the pieces say this one.
        from fastmdxplora.gui.telemetry import status_as_it_stands

        try:
            stands = status_as_it_stands(root)
        except Exception:  # noqa: BLE001 - a record, not a verdict
            stands = {}
        if stands.get("piece") and stands.get("status") == "stopped":
            return _stopped_unrecorded(root)
    manifest = _read(root / "manifest.json")
    if not isinstance(manifest, dict):
        return _stopped_unrecorded(root)
    failed = _failed_phase(manifest)
    if failed is None:
        return _stopped_unrecorded(root)
    name, refusal = failed
    remedy = remedy_for(refusal, study=root, where=f"the study's {name}")
    from fastmdxplora.simulation.resume import analysis_owed, how_a_resume_finds

    if analysis_owed(root) and (how_a_resume_finds(root) or {}).get("own"):
        # Its analyses of its joined pieces ended in an error of their own,
        # which a resume refuses: analysed again once put right, as its
        # round's sentence, its page and the Agent say.
        argv = ("explore", "--output", str(root), "--include", "analysis", "report",
                "--rerun")
        remedy = replace(remedy, fix="Put right what its analyses said, then analyse it again.",
                         command="fastmdx " + " ".join(argv), argv=argv, price=None)
    return [remedy]


def _stopped_unrecorded(root: Path) -> list[Remedy]:
    """A run stopped where its Manifest does not say so (stopped from the
    GUI before production, ended before it could write its end), as its
    live record says: carried on by `fastmdx resume`."""
    from fastmdxplora.gui.telemetry import status_as_it_stands
    from fastmdxplora.simulation.runner import STOPPED_CODE

    try:
        stands = status_as_it_stands(root)
    except Exception:  # noqa: BLE001 - a record, not a verdict
        return []
    if stands.get("status") != "stopped":
        return []
    if str(stands.get("stage") or "").lower() in ("analysis", "report"):
        # Stopped while analysed or reported again: the simulation is whole,
        # and `fastmdx resume` made an empty piece of it and failed. Analyze
        # again and Write it again are the way back, where they are.
        return []
    why = str(stands.get("latest_error") or "The run was stopped before it finished.")
    # What remains is the newest piece's, where the study was carried on.
    piece = stands.get("piece")
    folder = root / piece if isinstance(piece, str) and (root / piece).is_dir() else root
    return [_resume(STOPPED_CODE, why, "the study", [folder], root)]


#: The refusal said of a run that ended without recording its end.
INTERRUPTED_CODE = "simulation.run.interrupted"
#: A round's piece whose join failed (`telemetry._its_join_owed`).
JOIN_FAILED_CODE = "simulation.round.join_failed"
#: And of one asked to stop (`simulation.runner.STOPPED_CODE`).
STOPPED_REFUSAL = "simulation.run.stopped"


def _interrupted(root: Path) -> Remedy | None:
    """`fastmdx resume` for a run that ended without saying so
    (`telemetry.how_the_run_ended`), or None. Where its process was seen to
    be gone, the GUI may run it; where only a day of silence says so, the
    run may be on another machine, and carrying it on is the person's to
    decide once they have looked there."""
    from fastmdxplora.gui.telemetry import status_as_it_stands

    try:
        stands = status_as_it_stands(root)
    except Exception:  # noqa: BLE001 - a record, not a verdict
        stands = {}
    # A run that had taken every step it planned before its record went
    # quiet finished (the Python API writes no end of its own): it was
    # offered `fastmdx resume` beside a report of the whole run.
    if stands.get("status") != "interrupted" and not (
            stands.get("status") == "failed" and stands.get("join_owed")):
        # A piece whose join failed in its study's round is carried on as
        # one cut before its join is: said with the round's failure.
        return None
    ended = stands.get("ended_by")
    from fastmdxplora.gui.telemetry import ANALYSIS_OWED

    if ended == ANALYSIS_OWED or stands.get("join_owed"):
        # What these say in place of a resume's own words would hide why a
        # resume is refused.
        barred = _not_to_be_resumed([root], root)
        if barred is not None:
            return Remedy(
                code=(JOIN_FAILED_CODE if stands.get("status") == "failed"
                      else INTERRUPTED_CODE), where="the study",
                why="Its pieces are not yet joined and analysed.", fix=barred,
                decision=True)
    if ended == ANALYSIS_OWED:
        # Its simulation ended and was joined; what is owed runs here, and
        # nothing is carried on from a checkpoint. The card names its
        # subject ("The study:") before the reason.
        why = ("Its process ended after its pieces were joined, before their analyses and "
               "report had run.")
        remedy = _resume(INTERRUPTED_CODE, why, "the study", [root], root)
        from fastmdxplora.simulation.resume import how_a_resume_finds

        own = (how_a_resume_finds(root) or {}).get("own")
        if own:
            # Its analyses ended in an error of their own, which a resume
            # refuses: analysed again, as its round's sentence says.
            argv = ("explore", "--output", str(root), "--include", "analysis", "report",
                    "--rerun")
            return replace(
                remedy, why=f"Its analyses of its joined pieces ended in an error: {own}",
                fix="Put right what its analyses said, then analyse it again.",
                command="fastmdx " + " ".join(argv), argv=argv, price=None)
        unpriced = remedy.fix[remedy.fix.find(" The price is not given"):] if (
            " The price is not given" in remedy.fix) else ""
        return replace(remedy, fix="Run its analyses and report over the joined pieces."
                                   + unpriced)
    if stands.get("join_owed"):
        # Its last piece ran to its end, and its process ended before the
        # piece was joined (`telemetry._its_join_owed`): said in its own
        # words, never as a day of silence; `fastmdx resume` joins it.
        why = str(stands.get("latest_error") or "Its last piece was not joined.")
        # The study's own resume (`_resume` gives a run of several's), as
        # the health card gives it.
        if stands.get("status") == "failed":
            # What failed the join (its own refusal, said above) is put right
            # first: the same join run at once fails the same way, so it is
            # the person's to run, not run from here at once.
            return replace(_resume(JOIN_FAILED_CODE, why, "the study", [root], root,
                                   price=False),
                           fix="Put right what failed the join (above), then join it again "
                               "and run its analyses and report.", decision=True)
        return replace(_resume(INTERRUPTED_CODE, why, "the study", [root], root,
                               price=False),
                       fix="Join its last piece, then run its analyses and report.")
    if ended == "process":
        why = ("The run ended without recording its end: its process is gone "
               "(the machine restarted, or it was ended by a scheduler or by hand).")
    elif ended == "silence_elsewhere":
        # Said of its own span: an hour, its process on another machine or
        # container (`telemetry.SILENT_ELSEWHERE`); where is said after it.
        why = ("Nothing has been written for an hour, and its process was recorded on "
               "another machine or container: look there first, two runs must not write "
               "to one study.")
    else:
        why = ("Nothing has been written for a day, and no process on this machine "
               "runs it. If it runs on another machine or under a scheduler, look "
               "there first: two runs must not write to one study.")
    remedy = _resume(INTERRUPTED_CODE, why, "the study", [root], root)
    return remedy if ended == "process" else replace(remedy, decision=True)


def _of_a_batch(root: Path, batch: dict[str, Any]) -> list[Remedy]:
    planned = {str(p.get("run_id")): p for p in batch.get("planned") or []
               if isinstance(p, dict)}
    stopped: list[tuple[str, Path, str]] = []
    not_fetched: list[Any] = []
    unstarted: list[tuple[str, Path]] = []
    ended: list[tuple[str, Path]] = []
    windows: dict[int, tuple[str, Path, dict[str, Any] | None]] = {}
    remedies: list[Remedy] = []
    for run in batch.get("runs") or []:
        if not isinstance(run, dict):
            continue
        run_id = str(run.get("run_id") or "a run")
        folder = _folder_of(root, run)
        index = _window_index(planned.get(run_id))
        if run.get("status") == "skipped":
            said = str(run.get("message") or "")
            if said.startswith("Not started"):
                unstarted.append((run_id, folder))
            elif index is not None and said.startswith(("Not submitted", "Cancelled")):
                # Never run because another window failed: a window kept
                # must have its production, so these run with the failed one.
                windows[index] = (run_id, folder, None)
            continue
        if run.get("status") != "error":
            continue
        from fastmdxplora.batch.explorer import (CUT_IN_THE_ROUNDS, RESUME_REFUSED,
                                                 STOPPED_IN_THE_ROUNDS, WORKER_ENDED)

        if run.get("error_type") in (STOPPED_IN_THE_ROUNDS, CUT_IN_THE_ROUNDS):
            # Stopped or cut in its study's round: fixed as the round's own
            # sentence says (`stopping.round_ended`), never as a refusal of
            # its own with no code and no cost.
            continue
        if run.get("error_type") == WORKER_ENDED:
            # Its worker ended abruptly while it ran: carried on from its
            # last checkpoint, as a run stopped is.
            ended.append((run_id, folder))
            continue
        refusal = _refusal_of_run(run)
        if run.get("error_type") == "Stopped" or _retryable(refusal):
            code = str(refusal.get("code") or "")
            # Stopped with no refusal of its own (no phase recorded it: a
            # broken pool's survivor, a run stopped at once): a stop, never
            # "a refusal that has not been given a code yet".
            not_fetched.append(refusal)
            stopped.append((run_id, folder, code if _retryable(refusal) else STOPPED_REFUSAL))
            continue
        if index is not None:
            windows[index] = (run_id, folder, refusal)
            continue
        if run.get("error_type") == RESUME_REFUSED:
            # Its resume refused it, with what to do, which a refusal with no
            # code of its own said the software did not know.
            barred = _not_to_be_resumed([folder], root)
            if barred is not None:
                from fastmdxplora.analysis.joining import FRAMES_MISSING

                remedies.append(Remedy(
                    code=FRAMES_MISSING if "its run recorded" in barred else refusal.get(
                        "code", ""), where=run_id, why="It was not carried on.",
                    fix=barred, decision=True))
                continue
        remedies.append(remedy_for(refusal, study=folder, where=run_id))
    # What no resume carries on is said run by run beside what one does: a
    # metadynamics run cut short, offered with the others, was refused.
    barred = {run_id: why for run_id, folder in
              [(run_id, folder) for run_id, folder, _ in stopped] + list(ended)
              if (why := _not_to_be_resumed([folder], root)) is not None}
    if barred and (unstarted or len(barred) < len(stopped) + len(ended)):
        remedies.extend(Remedy(code=STOPPED_REFUSAL, where=run_id, why="It was cut short.",
                               fix=why, decision=True) for run_id, why in barred.items())
        stopped = [one for one in stopped if one[0] not in barred]
        ended = [one for one in ended if one[0] not in barred]
    if stopped or unstarted or ended:
        # A run ended with its worker is carried on from its last checkpoint,
        # as a run whose process is gone is.
        code = next((c for _, _, c in stopped if c != STOPPED_REFUSAL),
                    STOPPED_REFUSAL if stopped or not ended else INTERRUPTED_CODE)
        names = ([run_id for run_id, _, _ in stopped] + [run_id for run_id, _ in ended]
                 + [run_id for run_id, _ in unstarted])
        parts = []
        if stopped:
            parts.append(f"{_counted(len(stopped), 'run')} stopped where "
                         f"{'it' if len(stopped) == 1 else 'they'} can be carried on")
        if ended:
            parts.append(f"{_counted(len(ended), 'run')} ended with "
                         f"{'its worker' if len(ended) == 1 else 'their workers'}, killed "
                         "while running")
        if unstarted:
            parts.append(f"{_counted(len(unstarted), 'run')} did not start")
        why = ", ".join(parts[:-1]) + ((", and " if len(parts) > 2 else " and ")
                                       if len(parts) > 1 else "") + parts[-1]
        why = why[0].upper() + why[1:] + "."
        if code not in (STOPPED_REFUSAL, INTERRUPTED_CODE):
            why += f" {code_for(code).summary}"
        remedy = _resume(code, why, "the study",
                         [folder for _, folder, _ in stopped] + [f for _, f in ended]
                         + [f for _, f in unstarted], root,
                         unstarted=len(unstarted))
        remedies.insert(0, _covering(_or_from_files(remedy, not_fetched), names))
    if any(refusal is not None for _, _, refusal in windows.values()):
        from fastmdxplora.simulation.umbrella import windows_given_twice

        remedies.append(_failed_windows(root, batch, windows, several=windows_given_twice(
            (spec.get("options") or {}).get("simulation") for spec in planned.values())))
    try:
        remedies.extend(_umbrella(root, batch, planned, skip=set(windows)))
    except OutsideWorkspace as refusal:
        # Its `pmf.json` refused by a held read: the free energy's refusal
        # is not read, and the runs' remedies above still stand.
        remedies.append(_unread(refusal, root, "the free energy"))
    return remedies


def windows_again(study: str | Path, windows: Any, *,
                  force_constant: Any = None, duration_ns: Any = None) -> Remedy:
    """Umbrella windows the person names, run again at settings they name.

    Not an answer to a refusal: the person has looked at the windows and
    wants some of them again, held harder or run longer. The values are
    theirs; the software checks them, builds the command from the study's
    own record (`resolved_config.yml`, which says what every window ran
    with) and prices it at the study's own speed. Every other window is
    kept. Refused where the study has no windows, a window is not one of
    its own, or a value is not a positive number.
    """
    import math

    from fastmdxplora.refusals import StudyError
    from fastmdxplora.simulation.umbrella import spring_unit

    root = Path(study).expanduser().resolve()
    batch = _read(root / "batch_manifest.json")
    planned = {str(p.get("run_id")): p for p in (batch or {}).get("planned") or []
               if isinstance(p, dict)} if isinstance(batch, dict) else {}
    folders = {index: _folder_of(root, {"output_dir": None, "run_id": run_id})
               for run_id, spec in planned.items()
               if (index := _window_index(spec)) is not None}
    if not folders:
        raise StudyError("Windows are run again in an umbrella study, and this study "
                         "has none.", code="config.option.inapplicable")
    try:
        indices = sorted({int(i) for i in (windows if isinstance(windows, (list, tuple))
                                           else [windows])})
    except (TypeError, ValueError):
        raise StudyError("Name the windows to run again by their numbers.",
                         code="config.option.wrong_type") from None
    if not indices:
        raise StudyError("Name the windows to run again.",
                         code="config.option.missing_companion")
    unknown = [i for i in indices if i not in folders]
    if unknown:
        raise StudyError(
            f"This study has no window {', '.join(str(i) for i in unknown)}. "
            f"Its windows are numbered {min(folders)} to {max(folders)}.",
            code="config.option.not_permitted")
    values: dict[str, float | None] = {}
    for name, given in (("force constant", force_constant), ("length", duration_ns)):
        if given is None or given == "":
            values[name] = None
            continue
        try:
            number = float(given)
        except (TypeError, ValueError):
            number = float("nan")
        if not (math.isfinite(number) and number > 0):
            raise StudyError(f"A window's {name} has to be a positive number; "
                             f"{given!r} was given.", code="config.option.wrong_type")
        values[name] = number
    held, length = values["force constant"], values["length"]

    source = root / "resolved_config.yml"
    if not source.is_file():
        config = batch.get("config")
        source = Path(str(config)) if config else source
    argv = ["explore", "-c", str(source), "--output", str(root)]
    if length is not None:
        argv += ["--simulate-duration-ns", f"{length:g}"]
    argv += ["--rerun-window", *(str(i) for i in indices)]
    if held is not None:
        argv += ["--rerun-force-constant", f"{held:g}"]

    first = next(iter(planned.values()), {})
    variable = (((first.get("options") or {}).get("simulation") or {}).get("umbrella")
                or {}).get("collective_variable")
    named = _windows_named(indices)
    fix = f"Run {named} again"
    if held is not None:
        fix += f", held at {held:g} {spring_unit(variable)}"
    if length is not None:
        fix += f"{',' if held is None else ''} with {_ns(length)} of production" + (
            " each" if len(indices) > 1 else "")
    fix += ", keeping every other window, and recombine the free energy."

    def price() -> Price:
        production = equilibration = 0.0
        seconds: float | None = 0.0
        platform = ""
        for index in indices:
            planned_ns, again = _planned(folders[index])
            ns = length if length is not None else planned_ns
            production += ns
            equilibration += again
            rate, measured = _speed(folders[index], root)
            platform = platform or measured
            seconds = None if rate is None or seconds is None else seconds + rate * (ns + again)
        return Price(production_ns=_round(production), equilibration_ns=_round(equilibration),
                     runs=len(indices), seconds=seconds, platform=platform)

    cost, unpriced = _priced(price, root)
    return Remedy(
        code="", where=named, why="Asked for.", fix=fix + unpriced,
        settings=tuple(s for s, v in (("simulation.umbrella.force_constant", held),
                                      ("simulation.duration_ns", length)) if v is not None),
        **_command(argv),
        price=cost,
        covers=tuple(sorted(run_id for run_id, spec in planned.items()
                            if _window_index(spec) in indices)))


def _counted(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _or_from_files(remedy: Remedy, refusals: list[Any]) -> Remedy:
    """The remedy, saying too that a structure RCSB could not be asked for
    can be given as a file: on a closed cluster RCSB never answers, however
    long it is waited for."""
    urls = []
    for refusal in refusals:
        found = _as_refusal(refusal)
        step = found.details.get("step")
        if found.code == "environment.service.unreachable" and step:
            # A proxy's refusal, which no waiting changes.
            remedy = replace(remedy, fix=remedy.fix.replace(
                "Once the service answers again, carry", f"{step} Then carry", 1))
        url = str(found.details.get("url") or "")
        if (found.code == "environment.service.unreachable"
                and url.startswith("https://files.rcsb.org/download/") and url not in urls):
            urls.append(url)
    if not urls:
        return remedy
    said = urls if len(urls) < 4 else [*urls[:3], f"{len(urls) - 3} more"]
    listed = " and ".join(filter(None, [", ".join(said[:-1]), said[-1]]))
    return replace(remedy, fix=(
        f"{remedy.fix} Where this machine cannot reach RCSB, download {listed} on one that "
        "can, and run the study in a new folder with "
        + ("the file in place of its identifier." if len(urls) == 1 else
           "the files in place of their identifiers.")))


def _resume(code: str, why: str, where: str, folders: list[Path],
            study: Path | None, *, unstarted: int = 0, price: bool = True,
            reason: str = "") -> Remedy:
    """`fastmdx resume`, priced at what remains of each run it carries on.

    ``reason`` is the stop's whole message where ``why`` is only its first
    sentence; what the fix says of a checkpoint is not said twice."""
    barred = _not_to_be_resumed(folders, study) if not unstarted else None
    if barred is not None:
        return Remedy(code=code, where=where, why=why, fix=barred, decision=True)
    said = next((fix for prefix, fix in _RETRY_AFTER.items()
                 if code == prefix or code.startswith(prefix + ".")), _RETRY_OTHERWISE)
    carried = len(folders) - unstarted
    family = said[carried > 1] if carried else ""
    checkpoints = [_checkpoint_written(folder) for folder in folders]
    written = any(checkpoints)
    if carried and folders and not written and code in (
            STOPPED_REFUSAL, INTERRUPTED_CODE):
        # No checkpoint to carry it on from: it stopped before production.
        # Said of a stop only; what waits on something else (a service that
        # did not answer) keeps its own words.
        if any(checkpoint is None for checkpoint in checkpoints):
            family = ("Open the owning study's Overview to check its checkpoints "
                      "before choosing how to continue.")
        elif "checkpoint" in f"{why} {reason}":
            # The stop's own words already say there is no checkpoint (a
            # run stopped in equilibration): said again here, the card
            # read the same sentence twice.
            family = ("Run it again from the start." if carried == 1 else
                      "Run them again from the start.")
        else:
            family = ("Run it again: it stopped before production, so it wrote no "
                      "checkpoint to carry on from." if carried == 1 else
                      "Run them again: they stopped before production, so they wrote no "
                      "checkpoint to carry on from.")
    if unstarted:
        family += (" " if family else "") + (
            "The run that did not start is run." if unstarted == 1
            else "The runs that did not start are run.")
    production = equilibration = 0.0
    seconds: float | None = 0.0
    platform = ""
    unpriced = ""
    for folder in folders if price else []:
        try:
            left, again = _what_remains(folder)
        except OutsideWorkspace as refusal:
            # A record a held read refused: what remains is not known, which
            # is not the whole plan.
            unpriced = f" The price is not given, since {_not_read(refusal, study)}"
            break
        production += left
        equilibration += again
        rate, where_measured = _speed(folder, study)
        platform = platform or where_measured
        if rate is None or seconds is None:
            seconds = None
        else:
            seconds += rate * (left + again)
    cost = (Price(production_ns=_round(production), equilibration_ns=_round(equilibration),
                  runs=len(folders), seconds=seconds, platform=platform)
            if folders and price and not unpriced else None)
    if study is not None:
        from fastmdxplora.batch.explorer import campaign_of
        from fastmdxplora.simulation.runner import study_of_a_piece

        # A run of a study of several is carried on by its study's resume:
        # its own ran it alone and left its study's round unjudged. So is a
        # piece of a study, whose own leaves out what ran before it.
        study = study_of_a_piece(study) or study
        study = campaign_of(study) or study
    said = _command(["resume", str(study)]) if study else {"command": RESUME, "argv": ()}
    # Its rule's rounds still to come may extend its runs past their plan:
    # the price is a floor, and the ceiling is said.
    ceiling = _the_rule_may_extend(study) if study is not None else None
    if cost is not None and ceiling is not None:
        cost = replace(cost, lower_bound=True)
    from fastmdxplora.simulation.sampling_ask import length_said

    rounds = (f" Its stopping rule may then extend the runs, up to its "
              f"{length_said(ceiling)} ceiling." if ceiling is not None else "")
    return Remedy(code=code, where=where, why=why,
                  fix=(f"{family} Production already written is kept, and the "
                       "analyses run over the whole." if written or not folders
                       else family) + rounds + unpriced,
                  **said, price=cost)


#: How a run that `fastmdx resume` would refuse is said, before why.
NOT_CARRIED_ON = "It cannot be carried on as it is: "


def _not_to_be_resumed(folders: list[Path], study: Path | None) -> str | None:
    """What to say in place of `fastmdx resume` where it would refuse the
    study of one run: offered all the same, it was the last line on the
    screen after its own refusal. For runs of a study of several, only where
    none of ``folders`` can be: its resume carries the others on."""
    from fastmdxplora.simulation.resume import why_not_carried_on

    if study is None or not folders:
        return None
    whys = []
    try:
        for folder in folders:
            # A piece of a study is carried on by its study's resume.
            of = (folder.parent if folder.name.startswith("segment-")
                  and (folder.parent / "simulation").is_dir() else folder)
            why = why_not_carried_on(of)
            if why is None:
                return None
            whys.append(why.rstrip("."))
    except Exception:  # noqa: BLE001 - a record, not a verdict
        return None
    if len(whys) == 1:
        return f"{NOT_CARRIED_ON}{whys[0]}."
    return "None of them can be carried on as it is. " + " ".join(f"{why}." for why in whys)


def _the_rule_may_extend(study: Path) -> float | None:
    """The ceiling of a study whose stopping rule has rounds still to come
    (not determined, nor at its ceiling): its runs may be extended past
    their plan, up to it. None where it has no rule, its rule ended, or its
    record is not the reader's to read (a run's page, held to the run)."""
    where = Path(study) / "stopping.json"
    if not record_access.can_read(where):
        return None
    try:
        record = json.loads(record_access.read_text(where, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not record.get("targets"):
        return None
    if str(record.get("outcome") or "running") not in ("running", "stopped", "not_applied"):
        return None
    try:
        ceiling = float(record["max_duration_ns"])
    except (KeyError, TypeError, ValueError):
        return None
    return ceiling if ceiling > 0 else None


def _checkpoint_written(folder: Path) -> bool | None:
    """Whether a run in ``folder`` wrote a checkpoint to carry on from,
    there or in a piece carried on since; for a piece of a study, in the
    study or any piece of it. An extension stopped before its first
    checkpoint is carried on from the piece before it: it was said to have
    stopped before production, and to be run again. None when the owning
    study cannot be checked within the current reader's boundary."""
    folder = Path(folder)
    if (record_access.is_file(folder / "simulation" / "checkpoint.chk")
            or any(record_access.glob(folder, "segment-*/simulation/checkpoint.chk"))):
        return True
    study = folder.parent
    if folder.name.startswith("segment-") and not record_access.can_read(study / "resolved_config.yml"):
        return None
    return (folder.name.startswith("segment-")
            and record_access.is_file(study / "resolved_config.yml")
            and (record_access.is_file(study / "simulation" / "checkpoint.chk")
                 or any(record_access.glob(study, "segment-*/simulation/checkpoint.chk"))))


def _longer(code: str, why: str, where: str, root: Path, *, price: bool = True) -> Remedy | None:
    """More production, by what the withheld means asked for."""
    from fastmdxplora.simulation.sampling_ask import sampling_asked_for

    try:
        ask = sampling_asked_for(root)
    except Exception:  # noqa: BLE001 - a record, not a verdict
        ask = None
    if ask is None:
        return None
    return Remedy(
        code=code, where=where, why=why,
        fix=f"Extend the study in place by {_ns(ask.more_ns)}, which should give "
            f"{ask.said()} enough independent samples.",
        settings=("simulation.extra_ns",), config=ask.config(root),
        price=(Price(production_ns=ask.more_ns, seconds=ask.seconds,
                     platform=ask.platform, lower_bound=ask.lower_bound) if price else None))


# ---------------------------------------------------------------------------
# Umbrella windows
# ---------------------------------------------------------------------------
def _failed_windows(root: Path, batch: dict[str, Any],
                    windows: dict[int, tuple[str, Path, dict[str, Any] | None]], *,
                    several: bool = False) -> Remedy:
    """Windows that failed: what fixes the first, then run them again, with
    any never started because of it."""
    indices = sorted(windows)
    failed = [i for i in indices if windows[i][2] is not None]
    run_id, folder, refusal = windows[failed[0]]
    first = remedy_for(refusal, study=folder, where=run_id)
    then = ("Once that is decided, run" if first.decision else "Then run")
    if several:
        # A window's number names one run for each value swept.
        return Remedy(code=first.code, where=run_id, why=first.why,
                      fix=f"{first.fix} {then} `fastmdx resume {root}`, which runs what "
                          "failed or never started and keeps the rest.",
                      settings=first.settings, permitted=first.permitted,
                      decision=first.decision, **_command(["resume", str(root)]),
                      covers=(run_id,))
    fix = f"{first.fix} {then} {_windows_named(indices)} again, keeping the rest."
    if len(indices) > len(failed):
        fix += (f" {_counted(len(indices) - len(failed), 'window')} of those never "
                "started because of the failure, and a window kept must have its "
                "production.")
    cost, unpriced = _priced(
        lambda: _windows_again(root, [windows[i][1] for i in indices]), root)
    return Remedy(code=first.code, where=_windows_named(failed), why=first.why,
                  fix=fix + unpriced, settings=first.settings, permitted=first.permitted,
                  decision=first.decision,
                  **_rerun(root, batch, indices),
                  price=cost,
                  covers=tuple(windows[i][0] for i in indices))


def _umbrella(root: Path, batch: dict[str, Any], planned: dict[str, Any], *,
              skip: set[int]) -> list[Remedy]:
    """The free energy's own refusal, where it made one."""
    from fastmdxplora.simulation.umbrella import (
        free_energy_as_read,
        several_window_sets,
        windows_given_twice,
    )

    payload = free_energy_as_read(root, _read(root / "pmf.json"))
    if not isinstance(payload, dict) or not payload.get("refused"):
        return []
    why = _first_sentence(str(payload["refused"]))
    if payload.get("several_window_sets") or windows_given_twice(
            (spec.get("options") or {}).get("simulation") for spec in planned.values()):
        # No window to run again by its number and no other design: the
        # runs are several free energies.
        return [Remedy(
            code="config.option.conflicting", where="the free energy", why=why,
            # Its own words where it was refused for this, with whatever else
            # they say of its runs; another refusal is an earlier version's.
            fix=(str(payload["refused"]) if payload.get("several_window_sets")
                 or str(payload["refused"]).startswith("This study ran every umbrella window")
                 else several_window_sets(planned.values())).split(". ", 1)[1],
            settings=("simulation.umbrella",))]
    if payload.get("withheld"):
        return [Remedy(
            code="config.option.conflicting", where="the free energy", why=why,
            fix=str(payload["refused"]).split(". ", 1)[1],
            settings=("simulation.temperature_K",),
            **_command(["resume", str(root)]))]
    folders = {index: _folder_of(root, {"output_dir": None, "run_id": run_id})
               for run_id, spec in planned.items()
               if (index := _window_index(spec)) is not None}
    by_id = {index: run_id for run_id, spec in planned.items()
             if (index := _window_index(spec)) is not None}

    off = _windows_off_plan(planned, folders)
    if off:
        indices = sorted(off)
        cost, unpriced = _priced(
            lambda: _windows_again(root, [folders[i] for i in indices]), root)
        return [Remedy(
            code="config.option.conflicting", where=_windows_named(indices), why=why,
            fix="Run those windows again with the settings the config now gives them, "
                "keeping the rest; or restore the settings they ran with, which costs "
                "nothing." + unpriced,
            **_rerun(root, batch, indices),
            price=cost,
            covers=tuple(by_id[i] for i in indices))]

    thin = [t for t in payload.get("thin") or []
            if isinstance(t, dict) and int(t.get("window", -1)) not in skip]
    if thin:
        return [_thin_windows(root, batch, payload, thin, folders, by_id, why)]

    design = payload.get("next_study") or {}
    if isinstance(design, dict) and design.get("centres") and design.get("force_constants"):
        return [_a_new_design(root, payload, design, folders, why)]
    if skip:
        return []
    return [Remedy(
        code="simulation.windows.no_sampling", where="the free energy", why=why,
        fix="The refusal describes what each window sampled; no new set of windows "
            "could be designed from them.",
        settings=("simulation.umbrella.centres", "simulation.umbrella.force_constant"))]


def _thin_windows(root: Path, batch: dict[str, Any], payload: dict[str, Any],
                  thin: list[dict[str, Any]], folders: dict[int, Path],
                  by_id: dict[int, str], why: str) -> Remedy:
    """Windows that recorded too few values: longer, and by how much.

    A window's values after the discard grow in proportion to its
    production, so the length that gives the thinnest the values it needs
    is its own length scaled by the ratio. Rounded up; the others then have
    more than they need.
    """
    from fastmdxplora.simulation.resume import production_done_ns

    needed = int((payload.get("plan") or {}).get("minimum_samples") or 200)
    indices = sorted(int(t["window"]) for t in thin)
    longest = 0.0
    unscalable = False
    not_read = ""
    try:
        for entry in thin:
            index, samples = int(entry["window"]), int(entry.get("samples") or 0)
            folder = folders.get(index)
            try:
                done = production_done_ns(folder) if folder else 0.0
            except OutsideWorkspace:
                raise
            except Exception:  # noqa: BLE001
                done = 0.0
            if folder is not None and done <= 0:
                done = _planned(folder)[0]
            if samples <= 0 or done <= 0:
                unscalable = True
                continue
            longest = max(longest, done * needed / samples)
        rate, platform = _speed(folders.get(indices[0]), root)
        equilibration = _planned(folders.get(indices[0]))[1]
    except OutsideWorkspace as refusal:
        # A record a held read refused: how far a window got, or what it
        # planned, is not known, and the longest is not taken without it.
        not_read = _not_read(refusal, root)
    length = _round_up(longest) if longest > 0 and not not_read else None
    several = len(indices) > 1
    if length is None:
        fix = (f"Run {'them' if several else 'it'} again for longer; how much longer "
               + (f"is not given, since {not_read}" if not_read else
                  "cannot be read from a window that recorded nothing."))
        return Remedy(code="simulation.windows.no_sampling", where=_windows_named(indices),
                      why=why, fix=fix, settings=("simulation.duration_ns",),
                      **_rerun(root, batch, indices),
                      covers=tuple(by_id.get(i, str(i)) for i in indices))
    fix = (f"Run {'them' if several else 'it'} again with {_ns(length)} of production"
           f"{' each' if several else ''}, which should record the {needed} values a "
           f"histogram needs, keeping every other window.")
    if unscalable:
        fix += " One recorded nothing, so for it that length is a guess."
    seconds = None if rate is None else rate * len(indices) * (length + equilibration)
    return Remedy(
        code="simulation.windows.no_sampling", where=_windows_named(indices), why=why,
        fix=fix, settings=("simulation.duration_ns",),
        **_rerun(root, batch, indices, duration_ns=length),
        price=Price(production_ns=_round(length * len(indices)),
                    equilibration_ns=_round(equilibration * len(indices)), runs=len(indices),
                    seconds=seconds, platform=platform, lower_bound=unscalable),
        covers=tuple(by_id.get(i, str(i)) for i in indices))


def _a_new_design(root: Path, payload: dict[str, Any], design: dict[str, Any],
                  folders: dict[int, Path], why: str) -> Remedy:
    """Gaps between windows: the design the windows themselves measured."""
    centres = [round(float(c), 4) for c in design["centres"]]
    forces = [round(float(k)) for k in design["force_constants"]]
    covers = design.get("covers") or [centres[0], centres[-1]]
    worst = design.get("worst_predicted_overlap")
    fix = (f"Run a new study with the windows their sampling implies: {len(centres)} windows "
           f"from {float(covers[0]):g} to {float(covers[1]):g}")
    fix += (f", worst overlap {float(worst):.2f} predicted." if isinstance(worst, (int, float))
            else ".")
    fix += " Sampling these windows for longer would not close the gaps."
    some = next(iter(sorted(folders.items())), (None, None))[1]
    length, equilibration = _planned(some)
    rate, platform = _speed(some, root)
    seconds = None if rate is None else rate * len(centres) * (length + equilibration)
    return Remedy(
        code="simulation.windows.no_sampling", where="the windows", why=why, fix=fix,
        settings=("simulation.umbrella.centres", "simulation.umbrella.force_constant"),
        config={"simulation": {"umbrella": {"centres": centres, "force_constant": forces}}},
        price=Price(production_ns=_round(length * len(centres)),
                    equilibration_ns=_round(equilibration * len(centres)), runs=len(centres),
                    seconds=seconds, platform=platform))


def _windows_off_plan(planned: dict[str, Any], folders: dict[int, Path]) -> list[int]:
    from fastmdxplora.simulation.umbrella import plan_from_expanded, windows_off_the_plan

    plan = plan_from_expanded({"systems": [spec.get("options") or {}
                                           for spec in planned.values()]})
    if plan is None:
        return []
    return [index for index, _ in windows_off_the_plan(folders, plan)]


def _rerun(root: Path, batch: dict[str, Any], indices: list[int], *,
           duration_ns: float | None = None) -> dict[str, Any]:
    """`fastmdx explore --rerun-window` for these windows, as the command a
    person types and as the arguments the GUI runs it with."""
    config = batch.get("config")
    source = Path(str(config)) if config else None
    if source is None or not source.is_file():
        source = root / "resolved_config.yml"
    argv = ["explore", "-c", str(source), "--output", str(root)]
    if duration_ns is not None:
        argv += ["--simulate-duration-ns", f"{duration_ns:g}"]
    argv += ["--rerun-window", *(str(i) for i in indices)]
    return _command(argv)


def _command(argv: list[str]) -> dict[str, Any]:
    return {"command": "fastmdx " + shlex.join(argv), "argv": tuple(argv)}


def _windows_again(root: Path, folders: list[Path]) -> Price:
    """Windows run again from the top, each its whole plan."""
    production = equilibration = 0.0
    seconds: float | None = 0.0
    platform = ""
    for folder in folders:
        length, again = _planned(folder)
        production += length
        equilibration += again
        rate, measured = _speed(folder, root)
        platform = platform or measured
        seconds = None if rate is None or seconds is None else seconds + rate * (length + again)
    return Price(production_ns=_round(production), equilibration_ns=_round(equilibration),
                 runs=len(folders), seconds=seconds, platform=platform)


def _window_index(spec: Any) -> int | None:
    if not isinstance(spec, dict):
        return None
    block = ((spec.get("options") or {}).get("simulation") or {}).get("umbrella") or {}
    index = block.get("index") if isinstance(block, dict) else None
    return int(index) if isinstance(index, (int, float)) and not isinstance(index, bool) else None


def _windows_named(indices: list[int]) -> str:
    if len(indices) == 1:
        return f"window {indices[0]}"
    return "windows " + ", ".join(str(i) for i in indices[:-1]) + f" and {indices[-1]}"


# ---------------------------------------------------------------------------
# Records and arithmetic
# ---------------------------------------------------------------------------
def _read(path: Path) -> Any:
    """A JSON record, or None where it is not there or not JSON. Through
    `record_access`: in a read held to the study, a record linked out of it
    is refused (`OutsideWorkspace`), not read as none."""
    try:
        return json.loads(record_access.read_text(path, encoding="utf-8"))
    except OutsideWorkspace as refusal:
        # Named by its place, for the remedy to say which (`_not_read`).
        refusal.filename = refusal.filename or str(path)
        raise
    except (OSError, ValueError):
        return None


def _failed_phase(manifest: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    for phase in manifest.get("phases") or []:
        if isinstance(phase, dict) and phase.get("status") == "error":
            name = str(phase.get("name") or phase.get("phase") or "run")
            refusal = dict(phase.get("refusal") or {})
            refusal.setdefault("code", "unclassified")
            refusal.setdefault("message", str(phase.get("message") or ""))
            return name, refusal
    return None


def _refusal_of_run(run: dict[str, Any]) -> dict[str, Any]:
    for phase in run.get("phases") or []:
        if isinstance(phase, dict) and phase.get("status") == "error":
            refusal = dict(phase.get("refusal") or {})
            refusal.setdefault("code", "unclassified")
            refusal.setdefault("message", str(phase.get("message") or run.get("message") or ""))
            return refusal
    return {"code": "unclassified", "message": str(run.get("message") or "")}


def _retryable(refusal: dict[str, Any]) -> bool:
    code = str(refusal.get("code") or "")
    return known(code) and code_for(code).retryable


def _folder_of(root: Path, run: dict[str, Any]) -> Path:
    relative = run.get("output_dir_relative")
    if relative and (root / relative).is_dir():
        return (root / relative).resolve()
    given = run.get("output_dir")
    if given and Path(str(given)).is_dir():
        return Path(str(given)).resolve()
    return root / "runs" / str(run.get("run_id") or "")


def _covering(remedy: Remedy, names: list[str]) -> Remedy:
    from dataclasses import replace

    return replace(remedy, covers=tuple(names))


def _as_its_study_plans_it(folder: Path) -> dict[str, Any]:
    """A run's ``simulation`` block as its study planned it, from the
    study's `batch_manifest.json` (``runs/<run>`` of the study); empty where
    it is not planned there."""
    from fastmdxplora.batch.explorer import campaign_of

    study = campaign_of(folder)
    if study is None:
        return {}
    batch = _read(study / "batch_manifest.json")
    for planned in (batch.get("planned") or []) if isinstance(batch, dict) else []:
        if isinstance(planned, dict) and str(planned.get("run_id")) == folder.name:
            options = planned.get("options") if isinstance(planned.get("options"), dict) else {}
            simulation = options.get("simulation")
            return dict(simulation) if isinstance(simulation, dict) else {}
    return {}


def _files_for(names: list[str], copies: Any) -> tuple[tuple[str, ...], str]:
    """The settings, and what to give in them, for the ligands of a structure
    that carries no chemistry: a file for each copy it holds, as the refusal
    says (`setup.pipeline._as_files`)."""
    counted = copies if isinstance(copies, dict) else {}
    of = [(name, n if isinstance(n := counted.get(name), int) else 1) for name in names]
    form = (" The protonation in the file is the one simulated: the dictionary's ideal file "
            "is usually the neutral form.")
    if len(of) == 1 and of[0][1] == 1:
        return ("setup.ligand", "setup.ligand_name"), (
            f"Give an SDF or MOL2 file of {names[0]} in `setup.ligand`, and set "
            f"`setup.ligand_name: {names[0]}`." + form)
    said = ", ".join(name if n == 1 else f"{name} {n} times" for name, n in of)
    return ("setup.ligand",), (
        "Give a list of SDF or MOL2 files in `setup.ligand`, one for each copy the structure "
        f"holds ({said}), each file named for its ligand, and leave `setup.ligand_name` out."
        + form)


def _planned(folder: Path | None) -> tuple[float, float]:
    """(production, equilibration) in ns, as the run's own config plans them,
    resolved by the runner's own function: a run that names no length runs
    the runner's default, not none, and its equilibration is a number of
    steps, longer at a longer timestep."""
    import yaml

    from fastmdxplora.config.before_run import phases_planned
    from fastmdxplora.config.schema import SIMULATION
    from fastmdxplora.simulation.runner import plan_stages

    sim: dict[str, Any] = {}
    config: Any = None
    if folder is not None and not os.path.lexists(Path(folder) / "resolved_config.yml"):
        # A run that never started has no config of its own: its study's
        # plan of it (`batch_manifest.json`'s ``planned``) says its lengths,
        # where the package's defaults priced a run of 10 ps at hours.
        sim = _as_its_study_plans_it(Path(folder))
    elif folder is not None:
        resolved = Path(folder) / "resolved_config.yml"
        try:
            config = yaml.safe_load(record_access.read_text(resolved, encoding="utf-8")) or {}
            sim = dict(config.get("simulation") or {})
        except OutsideWorkspace as refusal:
            # Refused by a held read (`record_access`): not read, which is
            # not a run that names no length.
            refusal.filename = refusal.filename or str(resolved)
            raise
        except (OSError, yaml.YAMLError, AttributeError):
            sim = {}

    if isinstance(config, dict) and config and "simulation" not in phases_planned(config):
        return 0.0, 0.0  # Setup alone: nothing of the default lengths runs.

    def number(key: str, kind: type) -> Any:
        try:
            return None if sim.get(key) is None else kind(sim[key])
        except (TypeError, ValueError):
            return None

    timestep = number("timestep_fs", float) or float(
        SIMULATION.defaults().get("timestep_fs") or 2.0)
    steps = plan_stages(
        duration_ns=number("duration_ns", float), timestep_fs=timestep,
        nvt_steps=number("nvt_steps", int), npt_steps=number("npt_steps", int),
        production_steps=number("production_steps", int),
        nvt_duration_ns=number("nvt_duration_ns", float),
        npt_duration_ns=number("npt_duration_ns", float))
    per_ns = 1_000_000.0 / timestep
    return (steps["production_steps"] / per_ns,
            (steps["nvt_steps"] + steps["npt_steps"]) / per_ns)


def _not_read(refusal: OSError, study: Path | None) -> str:
    """The record a held read refused (`record_access`), named in ``study``
    where it is in it, and why it was not read."""
    import os

    place = Path(str(getattr(refusal, "filename", None) or ""))
    name = place.name or "a record"
    if study is not None and place.is_absolute():
        # The folder it is in resolved, never the record: that is the link.
        relative = os.path.relpath(os.path.join(os.path.realpath(place.parent), place.name),
                                   os.path.realpath(study))
        if not relative.startswith(".."):
            name = Path(relative).as_posix()
    return (f"{name} was not read: it leads out of the study, or to a file of it that "
            "is not one of its results.")


def _priced(price: Any, study: Path | None) -> tuple[Price | None, str]:
    """``price()``, and nothing to say; or, where a held read refused a
    record it needs (`record_access`), no price and why, for the fix."""
    try:
        return price(), ""
    except OutsideWorkspace as refusal:
        return None, f" The price is not given, since {_not_read(refusal, study)}"


def _what_remains(folder: Path) -> tuple[float, float]:
    """(production left, equilibration to run again) for a stopped run.

    Carried on from a checkpoint, a run needs only the rest of its
    production. One that stopped before production began starts again from
    the top, since setup and equilibration leave nothing to continue from.
    """
    from fastmdxplora.simulation.resume import extension_of

    planned, equilibration = _planned(folder)
    try:
        plan = extension_of(folder)
    except OutsideWorkspace:
        # A record a held read refused (`record_access`) is not read: what
        # remains is not known, and is not the whole plan.
        raise
    except Exception:  # noqa: BLE001 - a record, not a verdict
        plan = None
    if plan is not None and plan.possible:
        return max(0.0, plan.production_planned_ns - plan.production_done_ns), 0.0
    done = plan.production_done_ns if plan is not None else 0.0
    if done > 0:
        return max(0.0, planned - done), 0.0
    return planned, equilibration


def _speed(folder: Path | None, study: Path | None) -> tuple[float | None, str]:
    """Seconds per nanosecond at the speed this study ran, and where.

    The run's own record first, then any other run of the study: replicas
    and windows share the machine, and a run that stopped before production
    measured nothing of its own.
    """
    from fastmdxplora.simulation.pipeline import _refused
    from fastmdxplora.simulation.sampling_ask import _time_here

    candidates: list[Path] = []
    if folder is not None:
        candidates.append(Path(folder))
    if study is not None:
        candidates.append(Path(study))
        runs = Path(study) / "runs"
        if record_access.is_dir(runs):
            candidates.extend(sorted(p for p in record_access.iterdir(runs)
                                     if record_access.is_dir(p)))
    for candidate in dict.fromkeys(candidates):
        try:
            seconds, platform = _time_here(candidate, 1.0)
        except Exception:  # noqa: BLE001
            continue
        if seconds is not None and seconds > 0:
            return seconds, platform
        # Its cost record not read (a read held to the study refused it) is
        # not a run that wrote none: no other record's speed is given for it.
        if _refused(candidate / "simulation" / "cost.json"):
            return None, ""
    # A run that stopped wrote no cost record: the speed its live record
    # measured in production, which the Overview gives beside its platform
    # ("CPU, 4.314 ns/day") while this said no speed had been measured.
    for candidate in dict.fromkeys(candidates):
        rate, platform = _speed_it_recorded(candidate)
        if rate is not None:
            return rate, platform
    return None, ""


def _speed_it_recorded(folder: Path) -> tuple[float | None, str]:
    """Seconds per nanosecond from a run's live record, and its platform:
    its production samples, or its equilibration's where it stopped before
    production."""
    from datetime import datetime

    from fastmdxplora.gui.telemetry import read_metrics, read_status

    try:
        rows = read_metrics(folder, limit=None)
    except Exception:  # noqa: BLE001 - a record, not a verdict
        return None, ""
    status = read_status(folder)
    platform = str(status.get("platform") or "")
    # From the production's own steps and times: the live record's speed
    # is an average from the run's start, setup and minimisation in it, and
    # priced a stop's remainder three times what the sidebar's time left
    # said.
    timestep = status.get("timestep_fs")
    taken: dict[str, list[tuple[datetime, float]]] = {"production": [], "equilibration": []}
    for row in rows:
        stage = str(row.get("stage") or "").lower()
        kind = next((k for k in taken if k in stage), None)
        if kind is None:
            continue
        try:
            step = float(row.get("step"))
            when = datetime.fromisoformat(str(row.get("timestamp")).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        taken[kind].append((when, step))
    rate = _rate_of(taken["production"], timestep)
    if rate is not None:
        return rate, platform
    for row in reversed(rows):
        if "production" not in str(row.get("stage") or "").lower():
            continue
        try:
            speed = float(row.get("speed") or 0.0)
        except (TypeError, ValueError):
            continue
        if speed > 0:
            return 86400.0 / speed, platform
    # Stopped before production: its equilibration's steps cost what
    # production's do on the same system and machine. A run stopped six
    # minutes into NVT said no speed had been measured here.
    rate = _rate_of(taken["equilibration"], timestep)
    if rate is not None:
        return rate, platform
    return None, ""


def _rate_of(taken: list, timestep: Any) -> float | None:
    """Seconds per nanosecond between the first and last (time, step)."""
    if not (isinstance(timestep, (int, float)) and timestep > 0 and len(taken) >= 2):
        return None
    (began, first), (ended, last) = taken[0], taken[-1]
    seconds = (ended - began).total_seconds()
    ns = (last - first) * timestep * 1e-6
    # Seconds apart at least, or the clock's resolution is the rate.
    return seconds / ns if seconds >= 5 and ns > 0 else None


def _from_the_top(root: Path, spec: Any) -> Price | None:
    """A study run again from the top: its setup, equilibration and
    production. An analysis refusal reruns the analyses and no simulation."""
    if spec.phase in ("analysis", "report"):
        return Price(production_ns=0.0)
    production, equilibration = _planned(root)
    if production <= 0:
        return None
    rate, platform = _speed(root, root)
    seconds = None if rate is None else rate * (production + equilibration)
    return Price(production_ns=production, equilibration_ns=equilibration,
                 seconds=seconds, platform=platform)


def _first_sentence(message: str) -> str:
    text = " ".join(str(message or "").split())
    if not text:
        return ""
    match = re.search(r"(?<=[.!?])\s+(?=[A-Z`])", text)
    sentence = text[:match.start()] if match else text
    return sentence if sentence.endswith((".", "!", "?")) else sentence + "."


def _either(settings: tuple[str, ...]) -> str:
    quoted = [f"`{s}`" for s in settings]
    if len(quoted) == 1:
        return quoted[0]
    return ", ".join(quoted[:-1]) + f" or {quoted[-1]}"


def _round(value: float) -> float:
    """A sum of planned lengths, without the float noise of adding them."""
    return round(float(value), 9)


def _round_up(value: float) -> float:
    from fastmdxplora.simulation.sampling_ask import _round_up as up

    return up(value) if value > 0 else 0.0


def _ns(value: float) -> str:
    from fastmdxplora.simulation.sampling_ask import length_said

    return length_said(value)


def _duration(seconds: float) -> str:
    from fastmdxplora.simulation.sampling_ask import _duration as said

    return said(seconds)
