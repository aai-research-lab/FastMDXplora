"""An AI server that answers a streamed request with something else is said so.

The Agent page asks for its replies as a stream. A web page (a sign-in, a
wrong address) or nothing at all held no event, was read as a reply with no
words, asked for three times, and shown as "The reply was not a YAML
mapping.", where the command line said what it was and what to check.
"""

from __future__ import annotations

import http.server
import json
import threading

import pytest

from fastmdxplora.agent.models import ModelChoice, completion_for
from fastmdxplora.agent.propose import propose_config
from fastmdxplora.agent.turns import take_turn
from fastmdxplora.refusals import StudyError

WEB_PAGE = b"<!DOCTYPE html>\n<html><head><title>Sign in</title></head>\n<body>hi</body></html>\n"


@pytest.fixture
def server():
    """A server on loopback that answers each request with ``said``."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            held.asked += 1
            self.send_response(200)
            self.send_header("Content-Length", str(len(held.said)))
            self.end_headers()
            self.wfile.write(held.said)

        def log_message(self, *args):
            pass

    held = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    held.said, held.asked = b"", 0
    threading.Thread(target=held.serve_forever, daemon=True).start()
    held.url = f"http://127.0.0.1:{held.server_port}/v1"
    yield held
    held.shutdown()
    held.server_close()


def _text(server, heard=None):
    complete = completion_for(ModelChoice("compatible", "m", server.url))
    return lambda prompt: complete(prompt, (heard if heard is not None else []).append)


def _turn(server, shape="chat", heard=None):
    return take_turn(url=server.url, headers={}, shape=shape, model="m", system="s",
                     messages=[{"role": "user", "text": "hi"}], tools=[], label="x",
                     on_text=(heard if heard is not None else []).append)


@pytest.mark.parametrize(("said", "words"), [
    (WEB_PAGE, "not an AI model's reply (a web page, say)"),
    # A page's script with a line that begins as an event does.
    (WEB_PAGE.replace(b"hi", b"<script>$.ajax({\n url: '/in',\n data: {a: 1},\n});</script>"),
     "not an AI model's reply (a web page, say)"),
    (WEB_PAGE.replace(b"hi", b"<script>\ndata: {\"user\": null}\n</script>"),
     "not an AI model's reply (a web page, say)"),
    (b'{"choices": ["x"]}', "in a shape this does not recognise"),
    (b'{"content": ["x"]}', "in a shape this does not recognise"),
    (WEB_PAGE + b"." * 80 + b"\n" * 2_100_000, "not an AI model's reply (a web page, say)"),
    (b"", "answered with nothing"),
    (b": keep-alive\n\nevent: ping\n\n", "answered with nothing"),
    (b'{"hello": 1}', "in a shape this does not recognise"),
    (b"[1]", "in a shape this does not recognise"),
], ids=["web page", "a script", "a script's JSON", "odd choices",
        "odd content", "a long one", "nothing", "only a ping", "another object", "a list"])
def test_what_answered_is_said_once_and_not_asked_for_again(server, said, words):
    server.said = said
    with pytest.raises(StudyError, match="answered") as refused:
        propose_config("simulate 1L2Y", _text(server))
    assert words in str(refused.value) and server.url in str(refused.value)
    assert refused.value.code == "environment.service.unusable_response"
    assert server.asked == 1
    for shape in ("chat", "blocks"):
        with pytest.raises(StudyError, match="answered"):
            _turn(server, shape)


WHOLE = {
    "chat": {"choices": [{"message": {"content": "Hello.", "tool_calls": [
        {"function": {"name": "look", "arguments": '{"a": 1}'}},
        {"function": {"name": "find", "arguments": '{"b": 2}'}}]}, "finish_reason": "stop"}],
        "usage": {"completion_tokens": 3}},
    "blocks": {"type": "message", "content": [
        {"type": "text", "text": "Hello."},
        {"type": "tool_use", "id": "1", "name": "look", "input": {"a": 1}},
        {"type": "tool_use", "id": "2", "name": "find", "input": {"b": 2}}],
        "stop_reason": "stop", "usage": {"output_tokens": 3}},
}


@pytest.mark.parametrize("shape", list(WHOLE))
def test_a_reply_sent_whole_is_read(server, shape):
    """By a server that takes `stream` and does not stream."""
    server.said = json.dumps(WHOLE[shape], indent=1).encode()
    heard: list[str] = []
    assert _text(server, heard)("hi") == "Hello."
    turn = _turn(server, shape, heard=heard)
    assert heard == ["Hello.", "Hello."]
    assert (turn.text, turn.stop, turn.usage.output_tokens) == ("Hello.", "stop", 3)
    assert [(one.name, one.arguments) for one in turn.calls] == [
        ("look", {"a": 1}), ("find", {"b": 2})]


@pytest.mark.parametrize("said", [b'{"error": {"message": "overloaded"}}',
                                  b'{"object": "error", "message": "overloaded", "code": 404}'])
def test_an_error_sent_whole_is_the_provider_s(server, said):
    server.said = said
    whole = completion_for(ModelChoice("compatible", "m", server.url))
    for ask in (lambda: _text(server)("hi"), lambda: _turn(server), lambda: whole("hi")):
        with pytest.raises(StudyError, match="the provider said: overloaded"):
            ask()


def test_a_reply_with_no_words_is_an_empty_one(server):
    server.said = b'data: {"choices": [{"delta": {}}]}\n\ndata: [DONE]\n\n'
    proposal = propose_config("simulate 1L2Y", _text(server))
    assert [one.refusal.message for one in proposal.attempts] == ["The reply was empty."] * 3
    # What the evaluation asks again with is as registered.
    registered = propose_config("simulate 1L2Y", _text(server), as_registered=True)
    assert registered.attempts[0].refusal.message == "The reply was not a YAML mapping."


def test_a_stream_is_read_as_before(server):
    server.said = (b': hello\n\ndata: {"choices": [{"delta": {"content": "a"}}]}\n\nnot this\n\n'
                   b'data: not json\n\ndata: {"choices": [{"delta": {"content": "b"}}]}\n\n')
    assert _text(server)("hi") == "ab"
    assert _turn(server).text == "ab"
