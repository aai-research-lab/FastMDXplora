"""One turn of a conversation with an AI model, with tools, in each provider's shape.

:func:`fastmdxplora.agent.propose_config` began with a prompt in and text
out, and that is still what a test, a script or a lent AI model gives it.
This module adds the other way to talk to an AI model: a system prompt, the
conversation as turns, and the tools declared to the provider, so that a
reply is a structured call rather than text read by a pattern. Each
provider has its own wire shape for that; the differences are tabled here
and nowhere else, so the loop that uses a turn knows nothing about them.

What a turn gives back is the same whoever answered: the text the AI model
wrote, the tools it called with their arguments as data, and what the call
cost in tokens, cached and not.

Four things it does because a provider will, sooner or later:

**It retries what the provider says to retry.** A rate limit (429), an
overloaded service (529, 503) or a gateway that timed out (502, 504) is
asked again, after the provider's own ``Retry-After`` where it gives one,
else after 1, 2 and 4 seconds. Anything else is said at once, as is an
account with no credit left or a request too large for it (some say those
with a 429 too): asking again does not change it.

**It says when tools are not taken.** A server that speaks the chat shape
without tool calling answers a request carrying tools with a 400 saying it
does not support them. That, in the words such servers use and no others,
is :class:`NoToolCalling`, which the loop reads on a conversation's first
turn as "use the text protocol with this server", never as a failure. A 400
that only mentions tools (a result missing, a schema it could not read) is
a fault, and is said as one.

**It keeps the key out of what it says.** The key is in the headers and
never in the request's words; a provider's error that quotes it back has it
replaced before the error is raised.

**It caches what does not change.** The tools and the system prompt are
the same for every message of every conversation; marked for caching
where the provider asks to be told (content blocks), and left first where
it caches a repeated beginning by itself (the chat shape).
"""

from __future__ import annotations

import http
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, NoReturn

from fastmdxplora.credentials import redacted, usable_address
from fastmdxplora.refusals import CodedError, StudyError

__all__ = ["NoToolCalling", "ToolCall", "ToolSpec", "Turn", "Usage", "redacted", "take_turn"]

#: Statuses asked again, and how often in all.
RETRIED = (429, 502, 503, 504, 529)
MOST_TRIES = 4
#: The longest a provider's Retry-After is waited for, in seconds.
LONGEST_WAIT = 30.0

#: Replaced by the tests, so a retry is counted rather than waited for.
_sleep: Callable[[float], None] = time.sleep


@dataclass(frozen=True)
class ToolSpec:
    """A tool as it is declared to the AI model: its name, what it is for,
    and its arguments as a JSON schema."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    """A tool the AI model called, with its arguments as data."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Usage:
    """What the calls cost, in the provider's own counts."""

    calls: int = 0
    input_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: Usage) -> None:
        self.calls += other.calls
        self.input_tokens += other.input_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.output_tokens += other.output_tokens

    def as_record(self) -> dict[str, int]:
        return {"calls": self.calls, "input_tokens": self.input_tokens,
                "cache_read_tokens": self.cache_read_tokens,
                "cache_write_tokens": self.cache_write_tokens,
                "output_tokens": self.output_tokens}

    def said(self) -> str:
        """As a person reads it: '2 calls, 31,204 tokens in (28,770 cached), 412 out'.
        Tokens the provider kept for the next message are said too ("written
        to the cache"): they cost a little more once, and are why the next
        message reads most of its tokens from the cache."""
        sent = self.input_tokens + self.cache_read_tokens + self.cache_write_tokens
        parts = []
        if self.cache_read_tokens:
            parts.append(f"{self.cache_read_tokens:,} cached")
        if self.cache_write_tokens:
            parts.append(f"{self.cache_write_tokens:,} written to the cache")
        kept = f" ({', '.join(parts)})" if parts else ""
        return (f"{self.calls} call{'' if self.calls == 1 else 's'}, {sent:,} tokens in"
                f"{kept}, {self.output_tokens:,} out")


@dataclass(frozen=True)
class Turn:
    """One reply: its text, the tools called, and its cost."""

    text: str
    calls: tuple[ToolCall, ...] = ()
    usage: Usage = field(default_factory=Usage)
    stop: str = ""


class NoToolCalling(CodedError, Exception):
    """The server does not take tools. Not a failure: the text protocol
    is used with it instead, so it is never said to the person; its code
    is what it would be if it were."""

    default_code = "environment.service.unusable_response"


# ---------------------------------------------------------------------------
# The conversation, in one neutral shape
#
#   {"role": "user", "text": str}
#   {"role": "assistant", "text": str, "calls": [ToolCall, ...]}
#   {"role": "results", "results": [{"id", "name", "content", "is_error"}]}
# ---------------------------------------------------------------------------
def _blocks_body(model: str, system: str, messages: list[dict[str, Any]],
                 tools: list[ToolSpec], max_tokens: int,
                 cache_for: str = "5m") -> dict[str, Any]:
    """The content-block shape: system and tools cached, the conversation
    as blocks, each tool's result answering its call by id. ``cache_for``
    is how long the provider keeps them: ``"5m"`` (its default, written at
    1.25 times the input price) or ``"1h"`` (written at twice it), each
    renewed whenever it is read."""
    kept: dict[str, str] = {"type": "ephemeral"}
    if cache_for == "1h":
        kept["ttl"] = "1h"
    out: list[dict[str, Any]] = []
    for message in _alternating(messages):
        if message["role"] == "user":
            said = {"type": "text", "text": message["text"]}
            if out and out[-1]["role"] == "user":
                # After the tool results, in the same turn: two user turns
                # in a row are refused, and every result has to come in the
                # turn straight after its call.
                out[-1]["content"].append(said)
            else:
                out.append({"role": "user", "content": [said]})
        elif message["role"] == "assistant":
            content: list[dict[str, Any]] = []
            if str(message.get("text") or "").strip():
                content.append({"type": "text", "text": message["text"]})
            for call in message.get("calls") or ():
                content.append({"type": "tool_use", "id": call.id, "name": call.name,
                                "input": call.arguments})
            out.append({"role": "assistant",
                        "content": content or [{"type": "text", "text": "…"}]})
        else:
            out.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": r["id"], "content": str(r["content"]),
                 "is_error": bool(r.get("is_error"))} for r in message["results"]]})
    if out:
        # The conversation so far cached too, so a second look in one reply
        # reads what the first sent from the cache.
        last = out[-1]["content"][-1]
        last["cache_control"] = dict(kept)
    body: dict[str, Any] = {
        "model": model, "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system, "cache_control": dict(kept)}],
        "messages": out,
    }
    if tools:
        body["tools"] = [{"name": t.name, "description": t.description,
                          "input_schema": t.parameters} for t in tools]
    return body


def _chat_body(model: str, system: str, messages: list[dict[str, Any]],
               tools: list[ToolSpec], *, usage_in_stream: bool) -> dict[str, Any]:
    """The chat shape: the system prompt first, function tools, each result
    a message of its own answering its call by id."""
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for message in _alternating(messages):
        if message["role"] == "user":
            out.append({"role": "user", "content": message["text"]})
        elif message["role"] == "assistant":
            calls = message.get("calls") or ()
            text = message.get("text") if str(message.get("text") or "").strip() else None
            # Empty content is taken only beside tool calls; an empty turn
            # on its own (a reply that said nothing) is sent as an ellipsis.
            said: dict[str, Any] = {"role": "assistant",
                                    "content": text if (text or calls) else "\u2026"}
            if calls:
                said["tool_calls"] = [
                    {"id": c.id, "type": "function",
                     "function": {"name": c.name, "arguments": json.dumps(c.arguments)}}
                    for c in calls]
            out.append(said)
        else:
            for r in message["results"]:
                out.append({"role": "tool", "tool_call_id": r["id"],
                            "content": str(r["content"])})
    body: dict[str, Any] = {"model": model, "messages": out}
    if tools:
        body["tools"] = [{"type": "function",
                          "function": {"name": t.name, "description": t.description,
                                       "parameters": t.parameters}} for t in tools]
    if usage_in_stream:
        body["stream_options"] = {"include_usage": True}
    return body


def _alternating(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Two user turns in a row joined into one (a history that ends with the
    person's last message, then this message), so every provider reads the
    conversation as it requires: the person and the AI model in turn."""
    joined: list[dict[str, Any]] = []
    for message in messages:
        if (joined and message["role"] == "user" and joined[-1]["role"] == "user"):
            joined[-1] = {"role": "user", "text": joined[-1]["text"] + "\n\n" + message["text"]}
        else:
            joined.append(dict(message))
    if joined and joined[0]["role"] != "user":
        joined.insert(0, {"role": "user", "text": "(the conversation before this)"})
    return joined


# ---------------------------------------------------------------------------
# Reading a reply
# ---------------------------------------------------------------------------
def _arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {"unreadable": str(raw)[:400]}
    return parsed if isinstance(parsed, dict) else {"value": parsed}


def _id_of(given: Any, number: int) -> str:
    """A call's id, or one made for it where a server gave none: each result
    answers its call by id, so two calls must never share one."""
    return str(given) if given else f"call_{number}"


def _blocks_usage(usage: dict[str, Any] | None) -> Usage:
    usage = usage or {}
    return Usage(calls=1, input_tokens=int(usage.get("input_tokens") or 0),
                 cache_read_tokens=int(usage.get("cache_read_input_tokens") or 0),
                 cache_write_tokens=int(usage.get("cache_creation_input_tokens") or 0),
                 output_tokens=int(usage.get("output_tokens") or 0))


def _chat_usage(usage: dict[str, Any] | None) -> Usage:
    usage = usage or {}
    cached = int(((usage.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)
    return Usage(calls=1, input_tokens=max(0, int(usage.get("prompt_tokens") or 0) - cached),
                 cache_read_tokens=cached,
                 output_tokens=int(usage.get("completion_tokens") or 0))


def _blocks_reply(answer: dict[str, Any]) -> Turn:
    text, calls = [], []
    for part in answer.get("content") or []:
        if part.get("type") == "text":
            text.append(str(part.get("text") or ""))
        elif part.get("type") == "tool_use":
            calls.append(ToolCall(_id_of(part.get("id"), len(calls)), str(part.get("name")),
                                  _arguments(part.get("input"))))
    return Turn("".join(text), tuple(calls), _blocks_usage(answer.get("usage")),
                str(answer.get("stop_reason") or ""))


def _chat_reply(answer: dict[str, Any], url: str) -> Turn:
    choices = answer.get("choices") or []
    if not choices:
        raise StudyError(f"{url} answered in a shape this does not recognise: no choices.",
                         code="environment.service.unusable_response", url=url)
    message = choices[0].get("message") or {}
    calls = tuple(ToolCall(_id_of(c.get("id"), i), str((c.get("function") or {}).get("name")),
                           _arguments((c.get("function") or {}).get("arguments")))
                  for i, c in enumerate(message.get("tool_calls") or []))
    return Turn(str(message.get("content") or ""), calls, _chat_usage(answer.get("usage")),
                str(choices[0].get("finish_reason") or ""))


#: How much of an answer that is not a stream is read to see what it is.
_MOST_READ = 2_000_000


#: What an event of either shape has one of: a page's script may hold a line
#: `data: {"user": null}`.
_OF_A_REPLY = frozenset({"choices", "type", "error", "usage"})


class _SentWhole(Exception):
    """The answer to a request for a stream was one JSON object."""

    def __init__(self, answer: dict[str, Any]) -> None:
        super().__init__("sent whole")
        self.answer = answer


def events_in(response: Any, url: str):
    """Each server-sent event's data, as a dict, until the stream says done.

    An answer with no event in it is not a reply with no words: a web page
    was passed over line by line, and the Agent page said that the reply was
    not a YAML mapping, after asking three times. It is said to be one here,
    and a reply sent whole raises :class:`_SentWhole`."""
    kept: list[bytes] = []
    size, events = 0, False
    for raw in response:
        line = raw.decode("utf-8", "replace").strip()
        event: Any = None
        if line.startswith("data:"):
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                event = json.loads(data)
            except ValueError:
                pass
        if isinstance(event, dict) and (events or _OF_A_REPLY & set(event)):
            events, kept = True, []
            yield event
        elif not events and not line.startswith((":", "event:", "id:", "retry:")):
            # A web page's script may have a line that begins `data:` too.
            kept.append(raw)
            size += len(raw)
            if size > _MOST_READ:
                break
    if events:
        return
    whole = as_json(b"".join(kept), url)
    if isinstance(whole, dict):
        raise _SentWhole(whole)
    _refuse_the_shape(url)


def _refuse_the_shape(url: str) -> NoReturn:
    raise StudyError(
        f"{url} answered in a shape this does not recognise. An OpenAI-compatible server "
        "returns `choices[0].message.content`; Anthropic returns `content[].text`. Check "
        "the address: an OpenAI-compatible server's usually ends in /v1.",
        code="environment.service.unusable_response", url=url)


def whole_reply(answer: Any, url: str, secrets: Any = ()) -> Turn:
    """A reply sent whole, in either shape, or the error it is."""
    if isinstance(answer, dict):
        stop_on_an_error({"error": answer} if answer.get("object") == "error" else answer,
                         url, secrets)
        if isinstance(answer.get("content"), list) and all(
                isinstance(one, dict) for one in answer["content"]):
            return _blocks_reply(answer)
        if isinstance(answer.get("choices"), list) and any(
                isinstance(one, dict) for one in answer["choices"][:1]):
            return _chat_reply(answer, url)
    _refuse_the_shape(url)


def _stream_error(event: dict[str, Any], secrets: Any = ()) -> str:
    said = _Said.of(event, secrets)
    return f"I could not finish: the provider said: {said.shown or 'an error, with no reason'}"


def stop_on_an_error(event: dict[str, Any], url: str, secrets: Any = ()) -> None:
    """Raise where a streamed event is the provider's error, in either shape
    and beside a choice or not (OpenRouter sends both): passed over, a reply
    cut off would be taken as finished."""
    error = event.get("error")
    if isinstance(error, dict) and not any(error.values()) and (
            event.get("choices") or event.get("usage")):
        # A part of a reply with every field of an error there and none
        # filled. Alone, it is an error that gives no reason.
        error = None
    if event.get("type") != "error" and not error:
        return
    said = _stream_error(event, secrets)
    if _no_credit(_status_in(error, event), _Said.of(event, secrets)):
        raise StudyError(
            f"{said.rstrip('.')}. Add credit in the account this key belongs to, or give "
            "another key, in the Agent's settings or with `fastmdx agent model`.",
            code="environment.credentials.no_credit", url=url)
    raise StudyError(said, code="environment.service.unusable_response", url=url)


def _status_in(*held: Any) -> int:
    """The status an event gives in its ``code``, a number or its digits;
    0 where it gives none."""
    for one in held:
        code = str(one.get("code") or "") if isinstance(one, dict) else ""
        if re.fullmatch(r"[1-5]\d\d", code):
            return int(code)
    return 0


def _blocks_streamed(response: Any, on_text: Callable[[str], None] | None,
                     on_call: Callable[[str], None] | None, url: str,
                     secrets: Any = ()) -> Turn:
    text: list[str] = []
    blocks: dict[int, dict[str, Any]] = {}
    usage: dict[str, Any] = {}
    stop = ""
    for event in events_in(response, url):
        kind = event.get("type")
        stop_on_an_error(event, url, secrets)
        if kind == "message_start":
            usage.update((event.get("message") or {}).get("usage") or {})
        elif kind == "content_block_start":
            block = event.get("content_block") or {}
            blocks[int(event.get("index") or 0)] = {"type": block.get("type"),
                                                     "id": block.get("id"),
                                                     "name": block.get("name"), "json": ""}
            if block.get("type") == "tool_use" and on_call is not None:
                on_call(str(block.get("name")))
        elif kind == "content_block_delta":
            delta = event.get("delta") or {}
            if delta.get("type") == "input_json_delta":
                blocks.setdefault(int(event.get("index") or 0), {"json": ""})["json"] += str(
                    delta.get("partial_json") or "")
            elif delta.get("text"):
                piece = str(delta["text"])
                text.append(piece)
                if on_text is not None:
                    on_text(piece)
        elif kind == "message_delta":
            usage.update({k: v for k, v in (event.get("usage") or {}).items() if v is not None})
            stop = str((event.get("delta") or {}).get("stop_reason") or stop)
    used = [b for _, b in sorted(blocks.items()) if b.get("type") == "tool_use"]
    calls = tuple(ToolCall(_id_of(b.get("id"), i), str(b.get("name")), _arguments(b["json"]))
                  for i, b in enumerate(used))
    return Turn("".join(text), calls, _blocks_usage(usage), stop)


def _chat_streamed(response: Any, on_text: Callable[[str], None] | None,
                   on_call: Callable[[str], None] | None, url: str,
                   secrets: Any = ()) -> Turn:
    text: list[str] = []
    calls: dict[int, dict[str, Any]] = {}
    usage: dict[str, Any] = {}
    stop = ""
    for event in events_in(response, url):
        stop_on_an_error(event, url, secrets)
        if event.get("usage"):
            usage = event["usage"]
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                piece = str(delta["content"])
                text.append(piece)
                if on_text is not None:
                    on_text(piece)
            for part in delta.get("tool_calls") or []:
                if part.get("index") is not None:
                    index = int(part["index"])
                elif not calls or (part.get("id") and calls[max(calls)]["id"]
                                   and part["id"] != calls[max(calls)]["id"]):
                    # Some servers send each call whole and without its
                    # index: a new id is a new call, not more of the last.
                    index = max(calls) + 1 if calls else 0
                else:
                    index = max(calls)
                held = calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
                if part.get("id"):
                    held["id"] = str(part["id"])
                function = part.get("function") or {}
                if function.get("name"):
                    if not held["name"] and on_call is not None:
                        on_call(str(function["name"]))
                    held["name"] += str(function["name"])
                if function.get("arguments"):
                    held["arguments"] += str(function["arguments"])
            if choice.get("finish_reason"):
                stop = str(choice["finish_reason"])
    found = tuple(ToolCall(_id_of(c["id"], n), c["name"], _arguments(c["arguments"]))
                  for n, (_, c) in enumerate(sorted(calls.items())))
    return Turn("".join(text), found, _chat_usage(usage), stop)


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------
def _wait_for(error: urllib.error.HTTPError, attempt: int) -> float:
    given = error.headers.get("retry-after") if error.headers is not None else None
    try:
        return max(0.0, min(float(given), LONGEST_WAIT))
    except (TypeError, ValueError):
        return float(2 ** attempt)


#: How servers without tool calling say so. Only these: a 400 that merely
#: mentions tools (a schema it could not read, a result missing, a context
#: too long "in the functions") is a fault to be said, not a server to be
#: written to in text from then on.
_NO_TOOLS_SAID = (
    "does not support tools", "doesn't support tools", "do not support tools",
    "tools are not supported", "tool use is not supported",
    "tool calling is not supported", "tool calls are not supported",
    "function calling is not supported", "functions are not supported",
    "no endpoints found that support tool", "does not support function calling",
    "unrecognized request argument supplied: tools",
)


def _no_tools(status: int, detail: str) -> bool:
    """A refusal of the tools themselves, as servers without tool calling say it."""
    said = " ".join(detail.lower().split())
    return status in (400, 404, 422, 501) and any(words in said for words in _NO_TOOLS_SAID)


#: What a terminal or a page would act on, not show: a terminal's own
#: sequences, other control characters, and those that turn the order of
#: what is read around.
_NOT_SHOWN = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[\]P^_X][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[ -/]*[0-~]?|"
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def _plain(text: str) -> str:
    """What a service said, as it can be shown: nothing in it a terminal
    would act on, and no half of a character, which cannot be written out."""
    return re.sub(r"[\ud800-\udfff]", "\ufffd", _NOT_SHOWN.sub("", text))


@dataclass(frozen=True)
class _Said:
    """What a provider answered in place of a reply, read apart: its own
    codes, its sentence, and what is shown of it. A server may quote the
    request back (a validation error does), so what a refusal means is read
    from the codes and the sentence, never from the whole answer."""

    codes: frozenset[str]
    message: str
    shown: str
    #: A second sentence, given beside the error.
    beside: str = ""

    @classmethod
    def of(cls, answer: str | dict[str, Any], secrets: Any = ()) -> _Said:
        given: Any = answer
        if isinstance(answer, str):
            try:
                given = json.loads(answer)
            except (ValueError, RecursionError):
                given = None
        if isinstance(given, list) and given and isinstance(given[0], dict):
            given = given[0]
        if not isinstance(given, dict):
            text = _plain(str(answer).strip())
            return cls(frozenset(), "" if text.startswith("<") else text[:400],
                       redacted(text, secrets)[:400])
        error = given.get("error") or given
        beside = next((given[k] for k in ("message", "detail")
                       if isinstance(given.get(k), str) and given[k].strip()), "")
        message, other, codes = "", "", set()
        for held in (given, error, *((error.get("details"), error.get("metadata"))
                                     if isinstance(error, dict) else ())):
            if isinstance(held, dict):
                codes |= {str(held[k]).lower() for k in
                          ("type", "code", "error_code", "error_type", "limit_source")
                          if isinstance(held.get(k), str)}
        if isinstance(error, dict):
            message = next((error[k] for k in ("message", "detail")
                            if isinstance(error.get(k), str)), "") or beside
        else:
            message = str(error)
            if beside and beside.strip() != message.strip():
                other = beside
        raw = answer if isinstance(answer, str) else json.dumps(answer)
        # The sentence where there is one: the rest is punctuation to a
        # person. A router (OpenRouter) says only that the provider behind
        # it failed, and holds that one's answer apart: shown, not read, as
        # an account it speaks of is the router's own.
        shown = _one_said(message, other) or raw
        behind = error.get("metadata") if isinstance(error, dict) else None
        behind = behind.get("raw") if message and isinstance(behind, dict) else None
        if isinstance(behind, (str, dict)) and behind:
            shown = f"{shown} ({cls.of(behind, secrets).shown or behind})"
        return cls(frozenset(codes), message[:400], redacted(_plain(shown), secrets)[:400],
                   other[:400])

    def has(self, *codes: str) -> bool:
        return any(code in held for held in self.codes for code in codes)

    def says(self, *words: str) -> bool:
        return any(word in said.lower() for said in (self.message, self.beside)
                   for word in words)

    def starts(self, *words: str) -> bool:
        return any(said.strip().lower().startswith(words)
                   for said in (self.message, self.beside))


def _one_said(error: str, beside: str) -> str:
    """An error and the sentence beside it as one. A server may give a
    status's name as either ("Bad Request") and the reason as the other:
    the name goes first, and nothing is said twice."""
    if not beside:
        return error
    names = {status.phrase.lower() for status in http.HTTPStatus}
    first, then = error.strip().rstrip(" .:"), beside.strip()
    if then.rstrip(" .:").lower() in names and first.lower() not in names:
        first, then = then.rstrip(" .:"), error.strip()
    return then if then.lower().startswith(first.lower()) else f"{first}: {then}"


#: OpenRouter's 402 while other requests are still being answered: it passes.
_IN_FLIGHT = "openrouter_in_flight_budget"


def _spent(said: _Said) -> bool:
    """Whether a refusal is the account's credit or spending limit, by the
    codes OpenAI, Moonshot, Anthropic and OpenRouter give it, or the sentences
    Anthropic says it in on a 400."""
    return said.has("insufficient_quota", "exceeded_current_quota",
                    "credit_balance_exhausted", "spend_limit",
                    "usage_limit_exceeded", "billing_error",
                    "billing_hard_limit", "openrouter_guardrail_budget",
                    "openrouter_workspace_budget", "openrouter_key_limit") or (
        said.starts("your credit balance is too low",
                    "you have reached your specified api usage limits",
                    "you have reached your specified workspace api usage"))


def _no_credit(status: int, said: _Said) -> bool:
    return not said.has(_IN_FLIGHT) and (status == 402 or _spent(said))


def _too_large(status: int, said: _Said) -> bool:
    """A single request over what the account may send in a minute."""
    return status == 429 and said.starts("request too large")


def _no_such_model(status: int, answer: str, said: _Said, model: str) -> bool:
    if said.has("model_not_found"):
        return status in (400, 403, 404, 410)
    if status in (404, 410):
        # A page (a site's 404 in HTML) may say "model" anywhere; a
        # provider's answer about an AI model is JSON.
        return "model" in answer[:400].lower() and not answer.lstrip().startswith("<")
    # DeepSeek and OpenRouter say it with a 400, whose sentence names it.
    return status == 400 and (
        said.starts("model not exist")
        or bool(re.search(r"(?<![\w.-])" +
                          re.escape(model) + r"[`'\"]?\s+(?:is not a valid model|does not exist"
                          r"|doesn't exist|was not found|not found)",
                          f"{said.message}\n{said.beside}")))


#: Where a key or an address that was refused is given again.
GIVEN_AGAIN = " in the Agent's settings or with `fastmdx agent model`"


def opened(url: str, data: bytes, headers: dict[str, str], timeout: float) -> Any:
    """The service's answer to ``data`` posted to ``url``, to be read.

    The key's headers are for this address only: Python's client sends a
    request's headers on to wherever it is redirected, another server too,
    but not those marked as here. What answers there without the key (and
    without ``data``: a redirected post is asked as a get) is no answer to
    this, so the address it leads to is said. And where the request itself
    cannot be made, that client quotes what it could not send, the key's
    header or the address: said without it, and with nothing of it left
    behind the refusal."""
    url = usable_address(url, then=GIVEN_AGAIN)
    led_to, broken = "", False
    try:
        request = urllib.request.Request(url, method="POST", data=data)
        for name, value in headers.items():
            request.add_unredirected_header(name, value)
        response = urllib.request.urlopen(request, timeout=timeout)
        led_to = _led_to(url, response)
        if not led_to:
            return response
        response.close()
    except urllib.error.HTTPError as exc:
        led_to = _led_to(url, exc)
        if not led_to:
            raise
    except (urllib.error.URLError, OSError):
        raise
    except (ValueError, http.client.InvalidURL):
        # The address is usable (above), so with headers that can be sent
        # it is where it was sent on to that could not be read.
        broken = not all(_can_be_sent(value) for value in headers.values())
        led_to = "" if broken else ", which cannot be read"
    if broken:
        raise StudyError(
            "The request to the AI model's provider could not be made: its key or its "
            f"address holds something that cannot be sent. Give both again{GIVEN_AGAIN}.",
            code="environment.credentials.malformed")
    # A server's name is read in lower case, so a key given as one is too.
    secrets = [form for value in headers.values() for form in (value, value.lower())]
    raise StudyError(
        f"{url} sends requests on to another address{redacted(led_to, secrets)}. "
        + ("The key was not sent there. " if any(
            name.lower() in ("authorization", "x-api-key") for name in headers) else "")
        + "If that is the server you mean, give its address, up to "
        f"/v1,{GIVEN_AGAIN}.", code="environment.model.address")


def _can_be_sent(value: str) -> bool:
    return value.isascii() and value.isprintable()


def _led_to(url: str, answer: Any) -> str:
    """Where ``answer`` came from or points, where that is not ``url``, as
    it can be said: the server alone, since the rest of such an address may
    hold what signs a person in, or the key itself."""
    from urllib.parse import urljoin, urlsplit

    there = getattr(answer, "url", None)
    try:
        if getattr(answer, "code", None) in (301, 302, 303, 307, 308):
            # Not followed: a post is not sent on with one of the last two.
            there = urljoin(url, (answer.headers or {}).get("location") or "")
            if there == url:
                return ", without saying which"
        if not isinstance(there, str) or there == url:
            return ""
        asked, led = urlsplit(url), urlsplit(there)
        server, port = led.hostname or "", f":{led.port}" if led.port else ""
    except ValueError:
        return ", which cannot be read"
    if (led.scheme, led.netloc) == (asked.scheme, asked.netloc):
        return " on the same server"
    if not re.fullmatch(r"[a-z0-9.:_-]+", server) or len(server) > 100:
        return ", which cannot be read"
    return f", at {led.scheme}://{server}{port}"


def as_json(answer: bytes, url: str) -> Any:
    """A reply read as JSON, or said not to be."""
    try:
        return json.loads(answer)
    except (ValueError, RecursionError):
        pass
    if not answer.strip():
        raise StudyError(f"{url} answered with nothing. Check that the server there is an AI "
                         "model's, that it has the one chosen loaded, and that its address "
                         "ends as it should (an OpenAI-compatible server's usually in /v1).",
                         code="environment.service.unusable_response", url=url)
    raise StudyError(f"{url} answered with something that is not an AI model's reply (a web "
                     "page, say). Check the address: an OpenAI-compatible server's usually "
                     "ends in /v1. A sign-in page or a proxy can answer so too.",
                     code="environment.service.unusable_response", url=url)


def answer_of(error: urllib.error.HTTPError) -> str:
    """What the provider answered a request it refused; nothing where the
    connection failed while it was read, so its status is still said."""
    try:
        return error.read(65536).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        return ""


def asked_again(error: urllib.error.HTTPError, answer: str) -> bool:
    """Whether a refusal may pass if asked again after a wait: a rate limit
    or an overloaded service, not an account with no credit nor a request
    too large for it."""
    said = _Said.of(answer)
    if error.code == 402:
        return said.has(_IN_FLIGHT) and bool((error.headers or {}).get("retry-after"))
    return (error.code in RETRIED and not _no_credit(error.code, said)
            and not _too_large(error.code, said))


def refused(label: str, status: int, answer: str, url: str, model: str,
            secrets: Any = (), key_from: str = "", *,
            without_key: bool = False) -> StudyError:
    """A provider's refusal, said in words a person can act on, with its own
    sentence after them, every one of ``secrets`` replaced. What each means
    is read from ``answer`` (`_Said`); anything else is said as the provider
    said it. ``key_from`` names the environment's variable the key came
    from: giving another in the settings changes nothing while it is set.
    ``without_key``: none was sent."""
    from urllib.parse import urlsplit

    # An OpenAI-compatible server is named by its address, not by the
    # option's label ("Other (any OpenAI-compatible server)"), and lists
    # nothing to choose from: its names are typed.
    from fastmdxplora.agent.models import PROVIDERS

    read = _Said.of(answer, secrets)
    own_server = label == PROVIDERS["compatible"]["label"]
    # Host and port only: a base URL may carry a name and password.
    parts = urlsplit(url)
    host = f"{parts.hostname}:{parts.port}" if parts.port else (parts.hostname or url)
    who = f"The server at {host}" if own_server else label
    said = f" {'It' if own_server else label} said: {read.shown}" if read.shown else ""
    where = "in the Agent's settings or with `fastmdx agent model`"
    tries = f", still after {MOST_TRIES} tries" if status in RETRIED else ""
    service = "environment.service.unusable_response"
    first = (f" The key used is the one in {key_from}, which is used before a saved one: "
             "change it there, or unset it.") if key_from else ""
    if _no_credit(status, read):
        return StudyError(
            f"The account this key belongs to at {host if own_server else label} has no "
            f"credit left, or has reached a spending limit ({status}). The key itself is not "
            f"the problem. Add credit or raise the limit in that account, or ask whoever owns "
            f"it; or give a key from another account or provider, {where}.{first}{said}",
            code="environment.credentials.no_credit", url=url)
    if status == 402:
        return StudyError(
            f"{who} is still answering other requests for this account, and this one may cost "
            f"more than is left beside them ({status}). Ask again in a while, or add credit."
            f"{said}", code=service, url=url)
    if (status in (400, 403) and (read.has("content_policy", "content_filter", "invalid_prompt")
                                  or read.says("requires moderation", "input was flagged",
                                               "prompt was flagged", "content filter"))):
        return StudyError(
            f"The automatic content check at {host if own_server else label} refused this "
            f"text ({status}). It can happen with ordinary scientific text, and is not about "
            f"your key. Reword what you asked, or choose another AI model, {where}.{said}",
            code=service, url=url)
    if status in (400, 403) and (read.has("unsupported_country") or read.says(
            "country, region, or territory not supported", "user location is not supported")):
        return StudyError(
            f"{who} does not answer from this country or region ({status}), and another key "
            f"will not change that. Choose another provider, {where}. If you are on a VPN, it "
            f"may place you in another country: try without it.{said}",
            code="environment.credentials.refused", url=url)
    if _no_such_model(status, answer, read, model):
        if own_server:
            return StudyError(
                f"{who} has no AI model '{model}' ({status}): it is not there under that "
                f"name, or not loaded (a local server may need it pulled first). Give "
                f"another name {where}.{said}",
                code="environment.model.unknown", url=url, model=model)
        return StudyError(
            f"{who} has no AI model '{model}' for this key ({status}): it may have been "
            f"retired or renamed. Choose another {where}, from the list {who} gives "
            f"there.{said}", code="environment.model.unknown", url=url, model=model)
    if status == 401 and without_key:
        return StudyError(
            f"{who} takes no request without a key, and none is saved or set in "
            f"{PROVIDERS['compatible']['env']} ({status}). Give the key it was set up with, "
            f"{where}.{said}", code="environment.credentials.absent", url=url)
    if status == 403 and without_key:
        return StudyError(
            f"{who} refused the request, which was sent without a key ({status}). It may "
            f"want one: give it {where}. Or it may not take requests from here.{said}",
            code=service, url=url)
    if status in (401, 403):
        elsewhere = (" If the key works elsewhere, the provider may not serve the country or "
                     "network you are on.") if status == 403 else ""
        return StudyError(
            f"{who} refused the key ({status}): the key is not one it accepts, or it has "
            f"no access to the AI model chosen."
            + (f"{first} Or choose another AI model, {where}." if first else
               f" Give another key, or choose another AI model, {where}.")
            + f"{elsewhere}{said}",
            code="environment.credentials.refused", url=url)
    if status == 404:
        return StudyError(
            f"No AI model's endpoint is at {url} ({status}). Check the address: an "
            f"OpenAI-compatible server's usually ends in /v1.{said}", code=service, url=url)
    if _too_large(status, read):
        return StudyError(
            f"This request is larger than the account may send to "
            f"{host if own_server else label} in a minute ({status}), "
            f"so waiting does not help. Start a new conversation, choose an AI model with a "
            f"higher limit {where}, or raise the account's limit.{said}", code=service, url=url)
    if status == 429:
        return StudyError(
            f"{who} was sent too many requests, or too much text, in a short time for this "
            f"account ({status}){tries}. Wait a minute, or as long as it says, and ask again; "
            f"if it goes on, check the account's rate limits.{said}", code=service, url=url)
    if status >= 500:
        return StudyError(
            f"{who} failed on its side ({status}){tries}. Ask again later.{said}",
            code=service, url=url)
    return StudyError(f"{who} refused the request ({status}): {read.shown}",
                      code=service, url=url)


def take_turn(*, url: str, headers: dict[str, str], shape: str, model: str,
              system: str, messages: list[dict[str, Any]], tools: list[ToolSpec],
              label: str, timeout: float = 120.0, max_tokens: int = 8192,
              on_text: Callable[[str], None] | None = None,
              on_call: Callable[[str], None] | None = None,
              usage_in_stream: bool = False, cache_for: str = "5m",
              key_from: str = "") -> Turn:
    """Ask once, in ``shape`` (``"blocks"`` or ``"chat"``), retrying what the
    provider says to retry. The key is in ``headers`` and never in what is
    raised: an error message is the easiest place for a secret to escape
    into a log."""
    streamed = on_text is not None or on_call is not None
    if shape == "blocks":
        body = _blocks_body(model, system, messages, tools, max_tokens, cache_for)
    else:
        body = _chat_body(model, system, messages, tools,
                          usage_in_stream=streamed and usage_in_stream)
    if streamed:
        body["stream"] = True
    data = json.dumps(body).encode("utf-8")
    sent = dict(headers, **{"content-type": "application/json"})
    secrets = [value for name, value in headers.items()
               if name.lower() in ("authorization", "x-api-key", "api-key")]
    for attempt in range(MOST_TRIES):
        try:
            with opened(url, data, sent, timeout) as response:
                if streamed:
                    reader = _blocks_streamed if shape == "blocks" else _chat_streamed
                    try:
                        return reader(response, on_text, on_call, url, secrets)
                    except _SentWhole as sent:
                        turn = whole_reply(sent.answer, url, secrets)
                    if turn.text and on_text is not None:
                        on_text(turn.text)
                    for call in turn.calls if on_call is not None else ():
                        on_call(call.name)
                    return turn
                return whole_reply(as_json(response.read(), url), url, secrets)
        except urllib.error.HTTPError as exc:
            answer = answer_of(exc)
            if asked_again(exc, answer) and attempt < MOST_TRIES - 1:
                _sleep(_wait_for(exc, attempt))
                continue
            detail = redacted(_plain(answer), secrets)[:400]
            if tools and _no_tools(exc.code, detail):
                raise NoToolCalling(detail) from None
            raise refused(label, exc.code, answer, url, model, secrets,
                          key_from, without_key=not secrets) from None
        except urllib.error.URLError as exc:
            raise StudyError(f"Could not reach {url}: {exc.reason}",
                             code="environment.service.unreachable", url=url) from None
    raise StudyError(f"{label} was still busy after {MOST_TRIES} tries.",  # pragma: no cover
                     code="environment.service.unusable_response", url=url)
