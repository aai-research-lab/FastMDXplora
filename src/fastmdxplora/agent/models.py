"""Turning a stored provider choice into the function the agent needs.

:func:`fastmdxplora.agent.propose_config` takes a callable: prompt in, text
out. That is the whole interface, and it stays that way -- nothing in this
package constructs a client, and no provider is baked in.

What this module adds is one particular callable, built from a choice
somebody made once. It exists because "write fifteen lines of HTTPS" is a
reasonable thing to ask of a developer and an unreasonable thing to ask of
somebody who wants to run a simulation.

Three rules, and the first is the one that matters.

**The key never enters a study.** Not the config, not the manifest, not a
log line, not an error message. Those files get shared, pasted into
issues, and committed; a key in one is a key on the internet. It lives in
a file of its own with owner-only permissions, or in the environment, and
this module is the only thing that reads it.

**The environment wins.** ``ANTHROPIC_API_KEY`` and ``OPENAI_API_KEY`` are
checked before the stored file, because that is how a cluster job and a CI
run get a key without anybody storing one, and because it is what people
already expect.

**Which AI model wrote a study belongs in the record.** The provider and
the AI model's name, never the key. Six months on, "why did this study pick
300 K" has a different answer depending on whether a frontier AI model or a 7B
running on a laptop proposed it, and that is provenance like any other.

Two providers are offered by name. A third option takes any
OpenAI-compatible base URL, which covers DeepSeek, vLLM, Ollama,
OpenRouter and most local servers -- they speak the same shape, so there
is nothing to add per provider.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Callable
from typing import Any

from fastmdxplora.credentials import (
    read_from_its_server,
    sendable,
    shown_address,
    usable_address,
)
from fastmdxplora.refusals import StudyError
from fastmdxplora.user_dir import user_config_dir

__all__ = [
    "list_models",
    "default_model",
    "cache_for",
    "save_cache_for",
    "CACHE_FOR",
    "ModelChoice",
    "PROVIDERS",
    "model_path",
    "load_choice",
    "save_choice",
    "completion_for",
    "describe_choice",
]

#: What each provider needs. The differences between them are an endpoint,
#: an auth header and where the reply sits in the response -- a table, not
#: an integration.
PROVIDERS: dict[str, dict[str, Any]] = {
    "anthropic": {
        "label": "Anthropic",
        "url": "https://api.anthropic.com/v1/messages",
        #: None written in, as for OpenAI: a name written here goes stale
        #: the same way (`gpt-5` was shut down; `claude-opus-4-1` sat in
        #: this list and 404s). The newest `claude-sonnet` is read from
        #: Anthropic's list with the person's key (`list_models`), or the
        #: name is typed.
        "default_model": "",
        "models": (),
        "models_url": "https://api.anthropic.com/v1/models",
        "env": "ANTHROPIC_API_KEY",
        "auth": "x-api-key",
    },
    "openai": {
        "label": "OpenAI",
        "url": "https://api.openai.com/v1/chat/completions",
        #: None written in. `gpt-5` sat here and was shut down on
        #: 11 Dec 2026, so a person given it with no list to read had an AI
        #: model that refused its first request. The name is read from
        #: OpenAI's list with the person's key, or typed.
        "default_model": "",
        "models": (),
        "models_url": "https://api.openai.com/v1/models",
        "env": "OPENAI_API_KEY",
        "auth": "bearer",
    },
    "compatible": {
        # DeepSeek, vLLM, Ollama, OpenRouter, and anything else speaking
        # the OpenAI chat shape. One entry rather than one per vendor,
        # because a list of vendors goes stale and a protocol does not.
        "label": "Other (any OpenAI-compatible server)",
        #: Shown when this option is picked, because somebody choosing it
        #: knows they want DeepSeek or a local AI model and does not know the
        #: URL. Examples rather than a list of supported vendors: the
        #: protocol is what is supported, and a vendor list goes stale.
        "examples": (
            ("DeepSeek", "https://api.deepseek.com", "deepseek-chat"),
            ("OpenRouter", "https://openrouter.ai/api/v1",
             "anthropic/claude-sonnet-4-6"),
            ("Ollama (local)", "http://localhost:11434/v1", "llama3.1"),
            ("vLLM (local)", "http://localhost:8000/v1", "<your AI model>"),
        ),
        "url": "",
        "default_model": "",
        "env": "FASTMDX_MODEL_API_KEY",
        "auth": "bearer",
    },
}


def _address(provider: str, base_url: Any) -> str:
    """The server address a choice of ``provider`` carries: the one given
    for an OpenAI-compatible server, none for a provider with its own."""
    spec = PROVIDERS.get(provider) or {}
    return "" if spec.get("url") else str(base_url or "")


def _stored_address(record: dict[str, Any]) -> str:
    """The address of a stored record, read as a choice of it would carry
    it (a record written before carries any address it was given)."""
    return _address(str(record.get("provider", "")), record.get("base_url", ""))


@dataclass(frozen=True)
class ModelChoice:
    """Which AI model to ask, and where. Never the key."""

    provider: str
    model: str
    base_url: str = ""

    @property
    def url(self) -> str:
        if self.base_url:
            return self.base_url.rstrip("/") + "/chat/completions"
        return str(PROVIDERS[self.provider]["url"])

    @property
    def auth_style(self) -> str:
        return str(PROVIDERS[self.provider]["auth"])

    def as_record(self) -> dict[str, str]:
        """What goes in a manifest. Provider and AI model, and that is all."""
        record = {"provider": self.provider, "model": self.model}
        if self.base_url:
            record["base_url"] = self.base_url
        return record

    def __str__(self) -> str:
        where = f" at {shown_address(self.base_url)}" if self.base_url else ""
        return f"{PROVIDERS[self.provider]['label']}, {self.model}{where}"


#: The family each provider's default belongs to, and its version read from
#: a name: the newest of it a provider offers is the default.
_FAMILIES: dict[str, re.Pattern[str]] = {
    # claude-sonnet-4-6, claude-sonnet-4-5-20250929, claude-sonnet-5
    "anthropic": re.compile(r"^claude-sonnet-(\d+)(?:-(\d{1,2})(?!\d))?(?:-\d{8})?$"),
    # gpt-5, gpt-5.1, gpt-6.2-sol (the tier that replaced gpt-5), and their
    # dated snapshots (gpt-6.2-sol-2026-06-11); not gpt-5-mini,
    # gpt-6.1-terra, gpt-6-luna or gpt-4o, which are other tiers
    "openai": re.compile(r"^gpt-(\d+)(?:\.(\d+))?(?:-sol)?(?:-\d{4}-\d{2}-\d{2})?$"),
}

#: The family as a person reads it, for saying none of it was listed.
_FAMILY_SAID = {"anthropic": "`claude-sonnet`", "openai": "`gpt-N`, `gpt-N.M` or `gpt-N.M-sol`"}


def reads_newest(provider: str) -> bool:
    """Whether the AI model offered first is read from the provider's own
    list (Anthropic, OpenAI), not only typed (an OpenAI-compatible server)."""
    return provider in _FAMILIES


def none_suggested(provider: str, listed: Any, *, key_known: bool,
                   plain: bool = False) -> str:
    """Why no AI model is offered for ``provider``, as a person reads it:
    no key to ask with, the list not read, or none of the family in it.
    ``plain`` leaves out the backticks, for a page that shows text as it is."""
    label = PROVIDERS[provider]["label"]
    if listed:
        family = _FAMILY_SAID.get(provider, "such")
        if plain:
            family = family.replace("`", "")
        return (f"{label} lists no {family} AI model "
                "for this key, so type the AI model's name.")
    if not key_known:
        return (f"There is no key to read {label}'s list of AI models with (none "
                f"given, and {PROVIDERS[provider]['env']} not set), so type the AI "
                "model's name.")
    return (f"{label}'s list of AI models could not be read (the key refused, or "
            "no answer), so type the AI model's name.")


def default_model(provider: str, offered: Any = ()) -> str:
    """The AI model to offer first: the newest of the provider's family among
    those it offers, or ``""`` where it offers none of them (no key yet, or
    offline): none is written in for Anthropic or OpenAI (`gpt-5` sat there
    and was shut down).

    A default written in (`claude-sonnet-4-6`) stayed there as newer ones
    came out; a new person was offered last year's AI model with nothing to
    say there was another. The family is kept, not the newest of everything: a
    provider's newest may be its largest and dearest, or its smallest."""
    spec = PROVIDERS.get(provider) or {}
    written = str(spec.get("default_model") or "")
    family = _FAMILIES.get(provider)
    if family is None:
        return written
    best: tuple[tuple[int, int], int, str] | None = None
    for name in offered or ():
        found = family.match(str(name))
        if found is None:
            continue
        version = (int(found.group(1)), int(found.group(2) or 0))
        # Of one version, the shortest name: the alias, not a dated snapshot.
        ranked = (version, -len(str(name)), str(name))
        if best is None or ranked > best:
            best = ranked
    return best[2] if best is not None else written


#: How long the Agent's instructions are kept in the provider's cache
#: (Anthropic): "auto" is an hour on the GUI's Agent page, where a person
#: reads a plan before answering, and five minutes from the command line,
#: where a request is usually asked once.
CACHE_FOR = ("auto", "1h", "5m")


def cache_for(where: str = "command line", path: Path | None = None) -> str:
    """``"1h"`` or ``"5m"``: the setting stored with the choice, or for
    ``"auto"`` (and where none is stored), an hour on the page and five
    minutes anywhere else."""
    try:
        record = json.loads((path or model_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    chosen = str(record.get("cache_for") or "auto") if isinstance(record, dict) else "auto"
    if chosen in ("1h", "5m"):
        return chosen
    return "1h" if where == "page" else "5m"


def save_cache_for(value: str, path: Path | None = None) -> None:
    """Store how long the instructions are kept, beside the choice and
    keeping everything else in the file, the key included, owner-only."""
    if value not in CACHE_FOR:
        raise StudyError(f"The cache is kept for {', '.join(CACHE_FOR)}; not {value!r}.",
                         code="config.option.not_permitted", option="cache_for",
                         permitted=list(CACHE_FOR))
    target = path or model_path()
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    if not isinstance(record, dict):
        record = {}
    record["cache_for"] = value
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2), encoding="utf-8")
    try:
        target.chmod(0o600)
    except OSError:  # pragma: no cover - some filesystems refuse
        pass


def model_path() -> Path:
    """Where the choice is stored. Outside any study, on purpose."""
    return user_config_dir() / "model.json"


def load_choice(path: Path | None = None) -> ModelChoice | None:
    """The stored choice, or ``None`` where nothing has been set."""
    target = path or model_path()
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    provider = str(record.get("provider", ""))
    if provider not in PROVIDERS:
        return None
    # A provider with an address of its own is read without any other: a
    # choice saved with an OpenAI-compatible server's address left in it
    # sent this provider's key to that server.
    return ModelChoice(provider=provider,
                       model=str(record.get("model", "")),
                       base_url=_stored_address(record))


def save_choice(choice: ModelChoice, *, key: str = "",
                path: Path | None = None, remove_key: bool = False) -> Path:
    """Store the choice, and the key if one was given.

    The key goes in the same file because there is nowhere better that
    works on every platform without a dependency, and the file is owner-
    only. It is never copied anywhere else: :func:`as_record` does not
    carry it, and nothing writes this file into a study.

    Giving no key is the ordinary case on a shared machine -- the choice is
    stored, and the key comes from the environment at call time. A key
    saved before for the same provider and address stays saved: choosing
    again (another AI model once one is retired) does not lose it. With
    ``remove_key`` none is saved, the one saved before included. A key or an
    address that could not be used is refused, and nothing is written.
    """
    key = sendable(key, named="the key given")
    address = usable_address(_address(choice.provider, choice.base_url))
    target = path or model_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stored without an address where the provider has its own (see
    # `load_choice`).
    choice = ModelChoice(choice.provider, choice.model, address)
    record: dict[str, str] = dict(choice.as_record())
    if remove_key:
        key = ""
    elif not key:
        key = stored_key(choice, path=target)
    if key:
        record["api_key"] = key
    target.write_text(json.dumps(record, indent=2), encoding="utf-8")
    try:
        target.chmod(0o600)
    except OSError:  # pragma: no cover - some filesystems refuse
        pass
    return target


def stored_key(choice: ModelChoice, *, path: Path | None = None) -> str:
    """The key stored for this provider and address, or ``""``."""
    try:
        record = json.loads((path or model_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(record, dict):
        return ""
    if str(record.get("provider", "")) == choice.provider \
            and _stored_address(record) == choice.base_url:
        return str(record.get("api_key") or "").strip()
    return ""


def environment_key(provider: str) -> str:
    """The key in the environment for ``provider``, as it is there; ``""``
    where the variable is unset or holds only spaces or a line's end."""
    return str(os.environ.get(str(PROVIDERS[provider]["env"])) or "").strip()


def _key_from(provider: str) -> str:
    """The variable the key is taken from, ``""`` where it is the saved one."""
    return str(PROVIDERS[provider]["env"]) if environment_key(provider) else ""


def _key_for(choice: ModelChoice, path: Path | None = None) -> str:
    """The key, environment first; ``""`` for an OpenAI-compatible server
    given none.

    Environment before file so a cluster job, a CI run or a shared machine
    can supply one per session without anybody storing it, and so a stored
    key can be overridden for one run without editing anything.
    """
    env_name = str(PROVIDERS[choice.provider]["env"])
    from_env = environment_key(choice.provider)
    if from_env:
        return sendable(from_env, named=f"the key in {env_name}")
    try:
        record = json.loads((path or model_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    # A stored key is the stored choice's: never sent to another provider,
    # or another server, while a different one is being looked at.
    stored = str(record.get("api_key") or "").strip()
    if stored and str(record.get("provider", "")) == choice.provider \
            and _stored_address(record) == choice.base_url:
        return sendable(stored, named="the key saved for "
                        + str(PROVIDERS[choice.provider]["label"]),
                        then=" in the Agent's settings or with `fastmdx agent model`")
    if choice.provider == "compatible":
        # A server of one's own usually takes any request; one that wants a
        # key says so itself (`turns.refused`).
        return ""
    raise StudyError(
        f"No API key for {PROVIDERS[choice.provider]['label']}. Set "
        f"{env_name} in the environment, or run `fastmdx agent model` and "
        "give one when asked. The key is never written into a study, so it "
        "has to come from one of those two places.",
        code="environment.credentials.absent",
        provider=choice.provider, environment_variable=env_name,
    )



def list_models(choice: ModelChoice | None = None, *,
                path: Path | None = None, timeout: float = 10.0,
                key: str = "") -> tuple:
    """The AI models this provider currently has, asked of the provider.

    A list written into this file is stale the week after it is written,
    and an AI model released next month would simply be missing with nothing to
    explain why. Both hosted providers publish one at ``/v1/models``, and
    an OpenAI-compatible server serves the same path relative to its base
    URL, so a local Ollama answers this too.

    Returns the fallback in `PROVIDERS` when there is no key yet, when the
    provider cannot be reached, or when the answer is not the shape this
    expects: nothing for Anthropic and OpenAI, whose names are only read or
    typed. The panel's free-text option covers
    anything neither source knows. ``key``, where given, is asked with in
    place of the environment's or the stored one: the key a person has just
    typed, before anything is saved.
    """
    import http.client
    import json
    import urllib.error
    import urllib.request

    chosen = choice or load_choice(path=path)
    if chosen is None:
        return ()
    spec = PROVIDERS.get(chosen.provider) or {}
    fallback = tuple(spec.get("models") or ())

    url = spec.get("models_url")
    if not url and chosen.base_url:
        url = chosen.base_url.rstrip("/") + "/models"
    if not url:
        return fallback

    try:
        key = sendable(key, named="the key given") or _key_for(chosen, path)
    except StudyError:
        return fallback
    headers = {}
    if chosen.provider == "anthropic":
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    elif key:
        headers = {"Authorization": f"Bearer {key}"}

    try:
        payload = json.loads(read_from_its_server(
            urllib.request.Request(usable_address(url)), headers,
            timeout=timeout).decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, RecursionError,
            http.client.HTTPException, StudyError):
        return fallback

    # Anthropic and OpenAI both answer {"data": [{"id": ...}, ...]}.
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return fallback
    found = tuple(str(r["id"]) for r in rows
                  if isinstance(r, dict) and r.get("id") and str(r["id"]).isprintable())
    return found or fallback


def completion_for(choice: ModelChoice | None = None, *,
                   path: Path | None = None, timeout: float = 120.0,
                   where: str = "command line"):
    """Build the prompt-in, text-out function the agent takes. ``where`` it
    is asked from (``"page"`` for the GUI's Agent page) decides how long
    the instructions are cached where the setting is ``auto``.

    One HTTPS request per call, through the standard library. No client
    library, because a package that should not gain a dependency should
    not gain one for this either, and because the difference between the
    providers is an endpoint, a header and a field name.
    """
    import urllib.error
    import urllib.request

    settled = choice or load_choice(path)
    if settled is None:
        raise StudyError(
            "No AI model has been chosen. Run `fastmdx agent model` to pick one. "
            "Nothing in FastMDXplora needs an AI model unless you ask for the "
            "agent, so this only comes up when you do.",
            code="environment.model.unset",
        )

    def complete(prompt: str, on_text: Callable[[str], None] | None = None) -> str:
        """The AI model's reply to ``prompt``. With ``on_text``, asked for as a
        stream and handed to ``on_text`` piece by piece as it is written;
        the whole reply is returned either way. An exception from
        ``on_text`` (the page that asked has gone) ends the request."""
        key = _key_for(settled, path)
        if settled.auth_style == "x-api-key":
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
            body: dict[str, Any] = {
                "model": settled.model, "max_tokens": 4000,
                "messages": [{"role": "user", "content": prompt}]}
        else:
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            body = {"model": settled.model,
                    "messages": [{"role": "user", "content": prompt}]}
        headers["content-type"] = "application/json"
        if on_text is not None:
            body["stream"] = True

        from fastmdxplora.agent import turns

        url = settled.url
        for attempt in range(turns.MOST_TRIES):
            try:
                with turns.opened(settled.url, json.dumps(body).encode(), headers,
                                  timeout) as response:
                    if on_text is not None:
                        return _streamed(response, on_text, url, [key])
                    answer = turns.as_json(response.read(), url)
                break
            except urllib.error.HTTPError as exc:
                # The provider's own reason, and never the request that carried
                # the key. An error message is the easiest place for a secret
                # to escape into a log.
                said = turns.answer_of(exc)
                # Asked again where that can help (a rate limit, an overloaded
                # service), after the wait the provider gives.
                if turns.asked_again(exc, said) and attempt < turns.MOST_TRIES - 1:
                    turns._sleep(turns._wait_for(exc, attempt))
                    continue
                raise turns.refused(PROVIDERS[settled.provider]["label"], exc.code,
                                    said, url, settled.model,
                                    [key], _key_from(settled.provider),
                                    without_key=not key) from None
            except urllib.error.URLError as exc:
                raise StudyError(
                    f"Could not reach {url}: {exc.reason}",
                    code="environment.service.unreachable", url=url,
                ) from None

        if "content" in answer:  # Anthropic
            return "".join(part.get("text", "")
                           for part in answer.get("content", []))
        choices = answer.get("choices") or []  # OpenAI shape
        if choices:
            return str(choices[0].get("message", {}).get("content", ""))
        raise StudyError(
            f"{url} answered in a shape this does not recognise. "
            "An OpenAI-compatible server returns `choices[0].message."
            "content`; Anthropic returns `content[].text`.",
            code="environment.service.unusable_response", url=url,
        )

    # Said on the function, so a caller can tell a completion that streams
    # from one that answers whole (a test's, or another's).
    complete.streams = True  # type: ignore[attr-defined]

    def turn(system: str, messages: list[dict[str, Any]], tools: list[Any], *,
             on_text: Callable[[str], None] | None = None,
             on_call: Callable[[str], None] | None = None) -> Any:
        """One turn with the tools declared to the provider
        (:mod:`fastmdxplora.agent.turns`). A server that turns tools away
        raises :class:`~fastmdxplora.agent.turns.NoToolCalling`, for the
        conversation to be asked in text; it is noted only by
        ``turned_away``, which the loop calls when that was its first turn."""
        from fastmdxplora.agent.turns import take_turn

        key = _key_for(settled, path)
        if settled.auth_style == "x-api-key":
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
            shape = "blocks"
        else:
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            shape = "chat"
        return take_turn(url=settled.url, headers=headers, shape=shape,
                         model=settled.model, system=system, messages=messages,
                         tools=tools, label=str(PROVIDERS[settled.provider]["label"]),
                         timeout=timeout, on_text=on_text, on_call=on_call,
                         usage_in_stream=settled.provider == "openai",
                         cache_for=cache_for(where, path),
                         key_from=_key_from(settled.provider))

    def turned_away() -> None:
        """The server turned tools away on a conversation's first turn:
        noted, so later conversations with it use the text protocol from
        the start rather than being refused once each."""
        _note_no_tool_calling(path, settled)

    # Only where this server has not turned tools away before.
    if _takes_tools(path):
        complete.turn = turn  # type: ignore[attr-defined]
        complete.turned_away = turned_away  # type: ignore[attr-defined]
    return complete


def _takes_tools(path: Path | None = None) -> bool:
    """False once the chosen server has turned tools away (`tool_use: false`
    in the stored choice, beside the provider, AI model and address it was
    said of); True for any other choice, so a flag left from one server is
    never read as another's."""
    try:
        record = json.loads((path or model_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if record.get("tool_use") is not False:
        return True
    said_of = record.get("tool_use_of")
    now = {"provider": str(record.get("provider", "")), "model": str(record.get("model", "")),
           "base_url": _stored_address(record)}
    return not isinstance(said_of, dict) or said_of != now


def _note_no_tool_calling(path: Path | None = None,
                          choice: ModelChoice | None = None) -> None:
    """Record that the chosen server takes no tools, and which server that
    was, keeping everything else in the file, the key included, and its
    owner-only permissions. Not written where the file now holds another
    choice than the one that was asked."""
    target = path or model_path()
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    of = {"provider": str(record.get("provider", "")), "model": str(record.get("model", "")),
          "base_url": _stored_address(record)}
    if choice is not None and of != {"provider": choice.provider, "model": choice.model,
                                     "base_url": choice.base_url}:
        return
    record["tool_use"] = False
    record["tool_use_of"] = of
    try:
        target.write_text(json.dumps(record, indent=2), encoding="utf-8")
        target.chmod(0o600)
    except OSError:  # pragma: no cover - a read-only settings folder
        pass


def _streamed(response: Any, on_text: Callable[[str], None], url: str,
              secrets: Any = ()) -> str:
    """A reply read as server-sent events, in content blocks or the OpenAI chat shape,
    each piece of text handed on as it arrives, the whole returned."""
    from fastmdxplora.agent.turns import stop_on_an_error

    parts: list[str] = []
    for raw in response:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            event = json.loads(data)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        stop_on_an_error(event, url, secrets)
        piece = ""
        delta = event.get("delta")
        if event.get("type") == "content_block_delta" and isinstance(delta, dict):
            piece = str(delta.get("text") or "")  # content blocks
        else:
            choices = event.get("choices") or []  # OpenAI shape
            if choices and isinstance(choices[0], dict):
                piece = str((choices[0].get("delta") or {}).get("content") or "")
        if piece:
            parts.append(piece)
            on_text(piece)
    return "".join(parts)


def describe_choice(path: Path | None = None) -> str:
    """What is set, for `fastmdx agent model` and the agent panel."""
    settled = load_choice(path)
    if settled is None:
        return "No AI model chosen. Run `fastmdx agent model` to pick one."
    env_name = str(PROVIDERS[settled.provider]["env"])
    where = (f"{env_name} in the environment" if environment_key(settled.provider)
             else "the saved file" if _has_stored_key(path)
             else f"nowhere ({env_name} is not set and no key is saved)"
             + ("; the server is asked without one" if settled.provider == "compatible"
                else ""))
    said = f"{settled}\nKey read from: {where}"
    if not _takes_tools(path):
        said += ("\nThis server does not take tool calls, so the Agent writes to it "
                 "in plain text.")
    return said


def _has_stored_key(path: Path | None = None) -> bool:
    try:
        record = json.loads((path or model_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(str(record.get("api_key") or "").strip())
