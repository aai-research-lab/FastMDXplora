"""One study, three languages: a config file, a command, a script.

The GUI describes a study and hands back a config. But the same study has two
other languages the software already speaks -- the command line and the
Python API -- and somebody who decided everything in the form should not have
to translate by hand into either. Hand translation is where a flag gets the
wrong prefix or a block the wrong name, and the run that follows is not the
study the form described.

Both renderers here are derived rather than written:

**The command consults the live parser.** The CLI's flags come from the
schema plus hand-written exceptions (``analysis.include`` is
``--analyze-analyses``, because ``--analyze-include`` would collide with the
phase selector). Re-deriving those rules here would mean maintaining them
twice and disagreeing eventually; instead the parser is asked which option
string owns each setting, so the exceptions are honoured automatically and a
new schema field is spelled correctly the day it exists. The proof is a
round trip: the rendered command, parsed by the real parser, reproduces the
config it was rendered from.

**The script is the documented API, filled in.** ``FastMDXplora(system=...,
output_dir=..., options={...}).explore()`` -- the same blocks the config
holds, in the shape ``docs/api.md`` promises.
"""

from __future__ import annotations

import shlex
from typing import Any
from fastmdxplora.refusals import CodedError

__all__ = ["cli_command", "python_script", "UntranslatableSetting"]


#: Config blocks are nouns; the CLI's phase prefixes are verbs.
_BLOCK_TO_VERB = {
    "setup": "setup",
    "simulation": "simulate",
    "analysis": "analyze",
    "report": "report",
    # How the runs are scheduled: not a phase, and its flags carry its own
    # name. Left out of this table, a study's execution block was dropped
    # from its command without a word.
    "execution": "execution",
}


class UntranslatableSetting(CodedError, ValueError):
    """A setting the command line cannot say.

    Raised rather than silently dropped: a command that omits a decided
    setting runs a different study from the one the form described, and
    looks identical doing it. The config file is the language everything
    translates from, so it is always the fallback.
    """

    default_code = "config.untranslatable"


def _settled_defaults() -> dict[str, dict[str, Any]]:
    """Per phase, the value each setting takes when nothing asks for one.

    The schema's own defaults put through the loader's normalisation,
    because normalisation is part of what "nothing asks for one" means.
    `setup.ligand_resname` declares no default and is nonetheless "LIG" in
    every config that does not set it, mirrored from `ligand_name`, which
    does declare one -- so comparing against the raw schema default says a
    value was chosen when it was only settled.

    It reads as a detail until a resolved config, which names every
    setting, is translated: the command then carries
    `--setup-ligand-resname LIG` for a protein with no ligand in it.
    """
    global _SETTLED
    if _SETTLED is None:
        from fastmdxplora.config.loader import normalise_config
        from fastmdxplora.config.schema import PHASE_SCHEMAS

        bare = {phase: schema.defaults()
                for phase, schema in PHASE_SCHEMAS.items()}
        settled = normalise_config(bare)
        _SETTLED = {phase: dict(settled.get(phase) or {}) for phase in bare}
    return _SETTLED


#: Filled on first use; the schema does not change within a process.
_SETTLED: dict[str, dict[str, Any]] | None = None


def _worth_saying(phase: str, name: str, value: Any) -> bool:
    """Whether a setting needs stating, or the run would take it anyway.

    What lets a *full* config -- which restates every default on purpose,
    so the file is complete -- translate to a short command and a readable
    script rather than to every setting there is.
    """
    if value is None:
        return False
    settled = _settled_defaults().get(phase) or {}
    return not (name in settled and value == settled[name])


def _said_over_your_defaults(config: dict[str, Any], defaults: Any,
                             options: dict[str, tuple[str, Any]]) -> set[str]:
    """The settings a command would leave to its defaults that yours would
    then answer otherwise, by dotted name: 300 K given in a folder whose
    defaults say 310. One for each of yours, a spelling the command line can
    say where there is one (a config on record holds them all)."""
    if defaults is None:
        return set()
    from fastmdxplora.config.defaults_file import _answers, with_defaults

    unsaid = {f"{block}.{name}": value for block in _BLOCK_TO_VERB
              if isinstance(config.get(block), dict) for name, value in config[block].items()
              if not _worth_saying(block, name, value)}
    said = {key: ({name: value for name, value in held.items() if f"{key}.{name}" not in unsaid}
                  if key in _BLOCK_TO_VERB and isinstance(held, dict) else held)
            for key, held in config.items()}
    filled, names = with_defaults(said, defaults)
    over = set()
    for yours in names:
        block, _, key = yours.partition(".")
        if yours in unsaid and unsaid[yours] == (filled.get(block) or {}).get(key):
            continue
        spelled = [name for name in unsaid if _answers(yours, {name})]
        over.update([name for name in spelled if _can_be_said(options, name, unsaid[name])][:1]
                    or spelled[:1])
    return over


def _can_be_said(options: dict[str, tuple[str, Any]], name: str, value: Any) -> bool:
    block, _, key = name.partition(".")
    if value is None:
        return False
    try:
        _flag_for(options, f"{_BLOCK_TO_VERB[block]}__{key}", value)
    except UntranslatableSetting:
        return False
    return True


def _explore_options() -> dict[str, tuple[str, Any]]:
    """Each flag's long spelling -> (that spelling, its action), from the
    real parser.

    Keyed by the flag rather than by its dest: a boolean has two flags on
    one dest, `--x` and `--no-x`, and a table keyed by dest kept whichever
    came last and then reported the other direction as having no flag. So
    every command for a study that set a boolean against its default was
    refused as untranslatable.
    """
    from fastmdxplora.cli.main import _build_parser

    explore = _build_parser()._subparsers._group_actions[0].choices["explore"]
    table: dict[str, tuple[str, Any]] = {}
    for action in explore._actions:
        if not action.option_strings:
            continue
        # The last spelling is the long one (`-s`, `-system`, `--system`).
        table[action.option_strings[-1]] = (action.option_strings[-1], action)
    return table


def _flags_for_dest(options, dest: str) -> list[tuple[str, Any]]:
    return [(flag, action) for flag, action in options.values() if action.dest == dest]


def _setting_of(dest: str) -> str:
    """A flag's setting as a config names it: `simulation.minimize`."""
    verb, _, name = dest.partition("__")
    blocks = {said: block for block, said in _BLOCK_TO_VERB.items()}
    return f"{blocks.get(verb, verb)}.{name}" if name else dest


def _flag_for(options, dest: str, value: Any) -> tuple[str, Any]:
    """The option string that sets `dest` to `value`, honouring negations.

    A zero-argument flag can only say its own constant, so False under a
    ``--setup-x`` needs its ``--setup-no-x`` twin; where no spelling exists
    the setting is untranslatable and this says so rather than dropping it.
    """
    flags = _flags_for_dest(options, dest)
    if flags:
        if all(action.nargs == 0 for _flag, action in flags):
            for flag, action in flags:
                if action.const == value:
                    return flag, None
            raise UntranslatableSetting(
                f"The command line has no flag that sets {_setting_of(dest)} "
                f"to {value!r}; keep this study as a config file."
            )
        flag, _action = flags[-1]
        return flag, value
    raise UntranslatableSetting(
        f"The command line has no flag for {_setting_of(dest)}; "
        "keep this study as a config file."
    )


def _rendered(value: Any) -> list[str]:
    if isinstance(value, bool):
        # Never reached for nargs=0 flags; a valued flag taking a bool takes
        # the words the config file uses.
        return ["true" if value else "false"]
    if isinstance(value, (list, tuple)):
        # An item that is itself a block goes as JSON, which is YAML and
        # reads back exactly; str() of a dict is a Python repr, which YAML
        # tolerates and nobody should have to read.
        import json

        return [shlex.quote(json.dumps(item) if isinstance(item, (dict, list)) else str(item))
                for item in value]
    if isinstance(value, dict):
        # JSON is YAML, and reads back exactly; a Python repr does not.
        import json

        return [shlex.quote(json.dumps(value))]
    return [shlex.quote(str(value))]


def cli_command(config: dict[str, Any], *, defaults: Any = None) -> str:
    """The `fastmdx explore` invocation that runs this config.

    Raises :class:`UntranslatableSetting` for a config the command line cannot
    express, naming the setting -- the config file is the fallback spelling,
    and it always works -- and the loader's ``ConfigError`` (a ``ValueError``)
    for one that gives two spellings of its phases that disagree, which no
    command would run either.

    With ``defaults`` (your fastmdx-defaults.yml), a value that is
    FastMDXplora's own and not yours is said too: left out, the command took
    yours in the folder it was shown for.
    """
    # The dict arrives from a caller rather than through the loader, so a
    # study written with the earlier `include` is settled before the
    # command or the script is spelled out of it.
    from fastmdxplora.config.loader import canonical_phase_keys

    config = canonical_phase_keys(dict(config))
    options = _explore_options()
    parts: list[str] = ["fastmdx", "explore"]

    # A config names its inputs under `systems` so one protein and forty have
    # the same shape; the command line takes exactly one. One entry renders,
    # several do not -- a batch is a config-file study.
    system = config.get("system")
    if system is None:
        entries = config.get("systems") or []
        if len(entries) == 1 and isinstance(entries[0], dict):
            system = entries[0].get("system")
            # A name, or settings for this system alone, are what the
            # command line has no place for: `--system` alone ran the study
            # as `s1` with the system's own settings gone.
            carried = sorted(key for key in entries[0] if key != "system"
                             and not (key == "id" and entries[0]["id"] in (None, "", "s1")))
            if carried:
                raise UntranslatableSetting(
                    "This study gives its system " + " and ".join(
                        "a name" if key == "id" else f"its own `{key}` settings"
                        for key in carried)
                    + ", which the command line cannot carry; use the config file."
                )
        elif len(entries) > 1:
            raise UntranslatableSetting(
                f"This study names {len(entries)} systems, and the command "
                "line takes one; a batch is a config-file study."
            )
    if system is not None:
        parts += ["--system", shlex.quote(str(system))]
    if config.get("output"):
        parts += ["--output", shlex.quote(str(config["output"]))]
    for key in ("include_phase", "exclude_phase"):
        names = config.get(key)
        flag = "--" + key.replace("_", "-")
        if names:
            parts += [flag, *(shlex.quote(str(n)) for n in names)]
    # The two presentation settings the command line has flags for. Their
    # dests are their own names, not a phase's.
    from fastmdxplora.config.loader import STUDY_LEVEL_KEYS
    from fastmdxplora.config.schema import TOP_LEVEL

    for key in ("verbose", "explain", *STUDY_LEVEL_KEYS):
        value = config.get(key)
        if value is None or value == TOP_LEVEL.get(key).default:
            continue
        flag, rendered_value = _flag_for(options, key, value)
        parts.append(flag)
        if rendered_value is not None:
            parts += _rendered(rendered_value)

    over_yours = _said_over_your_defaults(config, defaults, options)
    for block, verb in _BLOCK_TO_VERB.items():
        settings = config.get(block)
        if not isinstance(settings, dict):
            continue
        for name, value in settings.items():
            # A value the run would take anyway needs no saying: the
            # command's own defaults supply it, and saying it would fail on
            # the first default the CLI only knows how to negate.
            if not _worth_saying(block, name, value):
                if f"{block}.{name}" not in over_yours:
                    continue
                if value is None:
                    raise UntranslatableSetting(
                        f"This study leaves `{block}.{name}` unset over the value in your "
                        "fastmdx-defaults.yml, which the command line cannot say; use the "
                        "config file.")
            flag, rendered_value = _flag_for(
                options, f"{verb}__{name}", value)
            parts.append(flag)
            if rendered_value is not None:
                parts += _rendered(rendered_value)
    # The axes, bracketed, which read back unambiguously whatever the values.
    if config.get("sweep"):
        import json

        from fastmdxplora.batch.sweep import normalize_sweep

        for axis, values in normalize_sweep(config["sweep"]).items():
            parts += ["--sweep", shlex.quote(f"{axis}={json.dumps(values)}")]
    return " ".join(parts)


def _top_level_default(key: str) -> Any:
    from fastmdxplora.config.schema import TOP_LEVEL

    field = TOP_LEVEL.get(key)
    return field.default if field is not None else None


def _literal(value: Any, indent: int = 8) -> str:
    """A Python literal, laid out the way a person would write it."""
    if isinstance(value, dict):
        if not value:
            return "{}"
        pad = " " * indent
        entries = ",\n".join(
            f"{pad}{key!r}: {_literal(item, indent + 4)}"
            for key, item in value.items()
        )
        return "{\n" + entries + ",\n" + " " * (indent - 4) + "}"
    return repr(value)


def python_script(config: dict[str, Any]) -> str:
    """The study as the documented Python API, ``docs/api.md``'s shape.

    Only the settings that were decided. A script is read, and a resolved
    config names every setting the run used -- rendered whole, the same
    study becomes a hundred lines of which four were chosen, and which
    four is the one thing a reader is looking for. The rest are the API's
    own defaults and passing them explicitly says nothing the call does
    not already do.
    """
    # The dict arrives from a caller rather than through the loader, so a
    # study written with the earlier `include` is settled before the
    # command or the script is spelled out of it.
    from fastmdxplora.config.loader import canonical_phase_keys

    config = canonical_phase_keys(dict(config))
    blocks = {}
    for name, settings in config.items():
        if name not in _BLOCK_TO_VERB or not isinstance(settings, dict):
            continue
        decided = {key: value for key, value in settings.items()
                   if _worth_saying(name, key, value)}
        if decided:
            blocks[name] = decided
    system = config.get("system")
    if system is None:
        entries = config.get("systems") or []
        if len(entries) == 1 and isinstance(entries[0], dict):
            system = entries[0].get("system")
    lines = [
        '"""This study, as a script.',
        "",
        "Written by the FastMDXplora GUI. The same settings, in the same",
        "blocks, as the config file -- run whichever language suits the",
        'machine in front of you."""',
        "",
        "import fastmdxplora as fastmdx",
        "",
    ]
    # What the keyword form cannot carry -- axes to sweep, more than one
    # system, how the runs are scheduled -- is handed over whole, as the
    # config it is. `config_data=` is the API's own form for that.
    shaped = [key for key in ("sweep", "execution") if config.get(key)]
    # And the study-level settings the keyword form has no place for: how
    # the study was written, its budget, why its settings have their values,
    # and the two presentation settings.
    shaped += [key for key in ("agent", "agent_model", "budget_hours", "decisions",
                               "verbose", "explain")
               if config.get(key) is not None
               and config.get(key) != _top_level_default(key)]
    entries = config.get("systems") or []
    # One system with a name or settings of its own is a whole study too:
    # the keyword form takes the structure alone, and the script dropped the
    # name the config gave it.
    several = len(entries) > 1 or (
        len(entries) == 1 and isinstance(entries[0], dict)
        and any(key != "system" and not (key == "id" and entries[0]["id"] in (None, "", "s1"))
                for key in entries[0]))
    # An umbrella block is a set of windows, expanded as a whole study is;
    # given to the keyword form, which runs one study directly, it ran one.
    windows = isinstance((config.get("simulation") or {}).get("umbrella"), dict)
    if shaped or several or windows:
        # `systems`, always: a whole study is validated as a config file is,
        # and a config file names its inputs as a list.
        study: dict[str, Any] = {}
        if several:
            study["systems"] = list(config["systems"])
        elif system is not None:
            study["systems"] = [{"system": system}]
        for key in ("output", "include_phase", "exclude_phase",
                    "verbose", "explain", "agent", "agent_model", "budget_hours",
                    "decisions"):
            if config.get(key) is not None:
                study[key] = config[key]
        study.update(blocks)
        for key in shaped:
            study[key] = config[key]
        lines += [f"study = fastmdx.FastMDXplora(config_data={_literal(study, 4)})", "",
                  "runs = study.explore()", "", "for run in runs:",
                  "    print(run.output_dir)", ""]
        return "\n".join(lines)
    lines += [
        "study = fastmdx.FastMDXplora(",
        f"    system={system!r},",
    ]
    if config.get("output"):
        lines.append(f"    output_dir={config['output']!r},")
    if blocks:
        lines.append(f"    options={_literal(blocks)},")
    lines.append(")")
    call = "study.explore("
    arguments = []
    # The config key, the flag and the API's parameter are one name, so
    # the script says what the config says.
    for key in ("include_phase", "exclude_phase"):
        if config.get(key):
            arguments.append(f"{key}={list(config[key])!r}")
    lines += ["", f"runs = {call}{', '.join(arguments)})", ""]
    lines += ["for run in runs:", "    print(run.output_dir)", ""]
    return "\n".join(lines)
