"""A key with a line's end or a curly quote in it is mended or refused, unshown.

Python's HTTP client refuses a header it cannot send by quoting it:
`Invalid header value b'Bearer <the whole key>\\r'`. A key pasted with its
line's end, or read from a file that ends in one, was said whole, in the
terminal and in an evaluation's record.
"""

from __future__ import annotations

import json
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fastmdxplora.credentials import sendable
from fastmdxplora.refusals import CodedError, StudyError
from tests.test_the_agent_replies_by_tool_calls import Provider

MARK = "Zq7Zq7"
KEY = f"sk-made-up-{MARK}-0123456789"
#: Inside the key, where no trimming mends it.
BROKEN = {"\r": "holds a line break", "\n": "holds a line break", "\t": "holds a tab",
          " ": "holds a space", "\x1b": "holds a control character",
          "\u2019": "holds a curly quote", "\u200b": "holds a curly quote, a hidden space"}
ADDRESS = "http://127.0.0.1:9/v1"


def _unshown(caught) -> str:
    """What was raised, held nowhere with the key: not in its words, its
    details, its traceback, or an exception left behind it."""
    said = str(caught.value)
    assert isinstance(caught.value, CodedError)
    assert caught.value.refusal.code == "environment.credentials.malformed"
    for text in (said, repr(caught.value), str(caught.value.refusal),
                 "".join(traceback.format_exception(caught.value))):
        assert MARK not in text
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    return said


@pytest.fixture()
def settings(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))
    return tmp_path / "settings"


def _choice(address=ADDRESS):
    from fastmdxplora.agent import ModelChoice

    return ModelChoice("compatible", "m", address)


@pytest.mark.parametrize("around", ["\r", "\n", "\r\n", " \t\n", "\u00a0"])
def test_a_line_s_end_around_a_key_is_taken_off(around):
    assert sendable(f"{around}{KEY}{around}", named="the key") == KEY


@pytest.mark.parametrize("nothing", ["", " ", "\r\n", None])
def test_nothing_is_nothing(nothing):
    assert sendable(nothing, named="the key") == ""


@pytest.mark.parametrize("character, kind", BROKEN.items())
def test_a_key_broken_inside_is_refused_by_what_is_in_it(character, kind):
    with pytest.raises(StudyError) as caught:
        sendable(f"{KEY}{character}{KEY}", named="the key in SOME_KEY")
    said = _unshown(caught)
    assert said.startswith(f"The key in SOME_KEY {kind}")
    assert "It is not shown here." in said


@pytest.mark.parametrize("given, wrong", [
    (f'"{KEY}"', "has quotes around it"), (f"Bearer {KEY}", 'starts with "Bearer"'),
    (f"FASTMDX_MODEL_API_KEY={KEY}", "starts with a variable's name and ="),
    (f"export ZENODO_TOKEN={KEY}", "starts with a variable's name and ="),
])
def test_more_than_a_key_is_refused(given, wrong):
    """Saved over a good one, and the key in it not known when quoted back."""
    with pytest.raises(StudyError) as caught:
        sendable(given, named="the key given")
    assert wrong in _unshown(caught)


@pytest.mark.parametrize("fine", ["abc+/==", "ABCD_KEYS/x=", "ollama", "a.b-c_d:e", "\"half"])
def test_a_key_of_any_plain_characters_is_taken(fine):
    assert sendable(fine, named="the key") == fine


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("where", ["environment", "saved"])
def test_a_key_with_its_line_s_end_reaches_the_provider_without_it(monkeypatch, settings,
                                                                   where, stream):
    from fastmdxplora.agent import completion_for, save_choice
    from fastmdxplora.agent.models import model_path

    reply = {"choices": [{"message": {"content": "hi"}, "delta": {"content": "hi"}}]}
    provider = Provider([reply] if stream else reply)
    try:
        save_choice(_choice(provider.url), key="" if where == "environment" else KEY)
        if where == "environment":
            monkeypatch.setenv("FASTMDX_MODEL_API_KEY", KEY + "\r\n")
        else:
            # Saved so by a version before this one.
            record = json.loads(model_path().read_text())
            record["api_key"] = KEY + "\r"
            model_path().write_text(json.dumps(record))
        assert completion_for()("hello", *([lambda _: None] if stream else [])) == "hi"
    finally:
        provider.close()
    assert provider.seen[0]["headers"]["authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize("character", BROKEN)
def test_a_broken_key_in_the_environment_is_refused_unshown_by_each_way_of_asking(
        monkeypatch, settings, character):
    from fastmdxplora.agent import completion_for, save_choice

    save_choice(_choice())
    broken = f"{KEY}{character}{KEY}"
    monkeypatch.setenv("FASTMDX_MODEL_API_KEY", broken)
    complete = completion_for()
    for ask in (lambda: complete("hello"),
                lambda: complete.turn("system", [{"role": "user", "text": "hi"}], ())):
        with pytest.raises(StudyError) as caught:
            ask()
        assert "The key in FASTMDX_MODEL_API_KEY holds" in _unshown(caught)


def test_a_broken_key_is_not_saved(settings):
    from fastmdxplora.agent import save_choice
    from fastmdxplora.agent.models import model_path

    save_choice(_choice(), key=KEY)
    before = model_path().read_text()
    with pytest.raises(StudyError) as caught:
        save_choice(_choice("http://127.0.0.1:10/v1"), key=f"{KEY}\n{KEY}")
    _unshown(caught)
    assert model_path().read_text() == before


def test_a_variable_holding_only_a_line_s_end_is_not_a_key(monkeypatch, settings):
    """It was sent as an empty key, in place of the one saved."""
    from fastmdxplora.agent import describe_choice, save_choice
    from fastmdxplora.agent.models import _key_for

    save_choice(_choice(), key=KEY)
    monkeypatch.setenv("FASTMDX_MODEL_API_KEY", "\n")
    assert _key_for(_choice()) == KEY
    assert "Key read from: the saved file" in describe_choice()


def _ask(url=ADDRESS, headers=None):
    from fastmdxplora.agent.turns import take_turn

    return take_turn(url=url, headers=headers or {}, shape="chat", model="m", system="s",
                     messages=[{"role": "user", "text": "hi"}], tools=[], label="The provider")


@pytest.mark.parametrize("headers", [{"Authorization": f"Bearer {KEY}\r"},
                                     {"x-api-key": f"{KEY}\u2019"}])
def test_no_error_from_the_request_itself_quotes_it(headers):
    """The last guard, for a header built some other way."""
    with pytest.raises(StudyError) as caught:
        _ask(headers=headers)
    assert "could not be made" in _unshown(caught)


@pytest.mark.parametrize("location, words", [
    ("", ", without saying which. The"), ("/v2/x", " on the same server. The"),
    (f"http://bob:{MARK}@127.0.0.1:9/v1", ", at http://127.0.0.1:9. The"),
    (f"http://h:{MARK}/", ", which cannot be read. The"),
    (f"http://bob%3A{MARK}%40h/", ", which cannot be read. The"),
    (f"http://[{MARK}/x", ""),  # Python 3.11 and later refuse this one themselves
    (f"http://{KEY}/", ", at http://[key]. The")])
def test_a_redirect_not_followed_is_said_with_no_more_than_its_server(location, words):
    provider = Provider((308, {}, {"location": location} if location else {}))
    try:
        with pytest.raises(StudyError) as caught:
            _ask(provider.url, {"Authorization": f"Bearer {KEY}"})
    finally:
        provider.close()
    assert not words or "sends requests on to another address" + words in str(caught.value)
    assert MARK.lower() not in str(caught.value).lower()


ADDRESSES = {
    f"http://bob:{MARK}@127.0.0.1:9/v1": "holds a name or a password before an @",
    f"bob:{MARK}@127.0.0.1:9/v1": "holds a name or a password before an @",
    f"http:/bob:{MARK}@127.0.0.1/v1": "holds a name or a password before an @",
    f"http://bob%3A{MARK}%40127.0.0.1:9/v1": "names no server that can be read",
    f"http://127.0.0.1:9/v1?key={MARK}": "goes on after a ?",
    f"{MARK}:9/v1": "does not start with http:// or https://",
    f"http://{MARK}/v 1": "holds a space",
    f"http://bob:{MARK}/x@127.0.0.1/v1": "holds a name or a password before an @",
    f"http:///{MARK}": "names no server that can be read",
}


@pytest.mark.parametrize("address, wrong", ADDRESSES.items())
def test_an_address_that_cannot_be_used_is_refused_before_it_is_saved(monkeypatch, settings,
                                                                      capsys, address, wrong):
    """Saved, it took the last address's key with it, could never answer, and
    its password was said."""
    from fastmdxplora.agent import completion_for, describe_choice, save_choice
    from fastmdxplora.agent.models import list_models, model_path
    from fastmdxplora.cli.main import _choose_model
    from fastmdxplora.gui.agent_panel import model_endpoint

    save_choice(_choice(), key=KEY)
    before = model_path().read_text()
    with pytest.raises(StudyError) as caught:
        save_choice(_choice(address), key=KEY)
    assert wrong in str(caught.value) and MARK not in str(caught.value)
    assert caught.value.refusal.code == "environment.model.address"
    said = model_endpoint({"provider": "compatible", "model": "m", "base_url": address,
                           "api_key": KEY})
    assert said["code"] == "environment.model.address" and MARK not in json.dumps(said)
    answers = iter(["3", address])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert _choose_model() == 1
    assert model_path().read_text() == before
    # One saved by a version before this one.
    record = json.loads(before)
    record["base_url"] = address
    model_path().write_text(json.dumps(record))
    complete = completion_for()
    for ask in (lambda: complete("hello"), lambda: _ask(address + "/chat/completions"),
                lambda: complete.turn("system", [{"role": "user", "text": "hi"}], ())):
        with pytest.raises(StudyError) as caught:
            ask()
        assert MARK not in str(caught.value) + str(caught.value.refusal)
        assert caught.value.__context__ is None
    assert list_models(_choice(address), key=KEY) == ()
    assert MARK not in describe_choice() + capsys.readouterr().out
    shown = model_endpoint({})["current"]["base_url"]
    assert MARK not in shown
    # Saved again as the page shows it, it is refused: the key saved is kept.
    kept = model_path().read_text()
    assert model_endpoint({"provider": "compatible", "model": "m",
                           "base_url": shown})["ok"] is False
    assert model_path().read_text() == kept


@pytest.mark.parametrize("address", [
    "http://localhost:11434/v1", "https://api.example.org", " http://[::1]:8000/v1 ",
    "HTTPS://openrouter.ai/api/v1", "http://127.0.0.1/a/@b/v1"])
def test_an_ordinary_address_is_taken(address):
    from fastmdxplora.credentials import shown_address, usable_address

    assert usable_address(address) == address.strip()
    assert shown_address(address) == address.strip()


@pytest.mark.parametrize("payload, words", [
    ({"model": "m", "base_url": "  "}, "needs a base URL"),
    ({"model": KEY, "base_url": ADDRESS}, "looks like a key"),
])
def test_the_page_saves_neither_no_address_nor_a_key_as_the_model(settings, payload, words):
    from fastmdxplora.agent import save_choice
    from fastmdxplora.agent.models import model_path
    from fastmdxplora.gui.agent_panel import model_endpoint

    save_choice(_choice(), key=KEY)
    before = model_path().read_text()
    said = model_endpoint({"provider": "compatible", "api_key": KEY, **payload})
    assert said["ok"] is False and words in said["error"] and MARK not in json.dumps(said)
    assert model_path().read_text() == before


@pytest.mark.parametrize("name, key", [
    ("sk-" + "a1" * 10, True), ("gsk_" + "a1" * 10, True), ("AIza" + "a1" * 16, True),
    ("Bearer sk-" + "a1" * 10, True), ("OPENAI_API_KEY=sk-" + "a1" * 10, True),
    ("'sk-" + "a1" * 10 + "'", True), ("ft:gpt-4o-mini:lab::a1b2c3", False),
    ("f" * 32, True), ("acme/mistral-sk-7b-instruct-v0.3", False), ("m", False),
    ("acme/my-key-value-transformer-7b", False), ("api-gpt-oss-120b-instruct", False)])
def test_a_key_given_as_the_model_s_name_and_a_name_that_only_holds_a_shape(name, key):
    from fastmdxplora.credentials import is_a_key

    assert is_a_key(name, "f" * 32) is key


@pytest.mark.parametrize("status, path", [
    (302, "/x"), (302, f"/login?token={KEY}"), (302, f"/a#t={KEY}"), (302, f"/k/{KEY}"),
    (307, f"/login?token={KEY}"), (308, "/x")])
def test_the_key_is_not_sent_on_to_where_a_server_redirects(settings, status, path):
    """And only the server is said: the rest may hold the key, or what signs
    a person in."""
    from fastmdxplora.agent.models import list_models

    seen = []

    class Elsewhere(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            seen.append({k.lower(): v for k, v in self.headers.items()})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data": [{"id": "a"}]}')

    there = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)

    class Sends(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.command == "POST":
                self.rfile.read(int(self.headers["content-length"]))
            asked.append(self.headers.get("authorization"))
            self.send_response(status)
            self.send_header("location", f"http://localhost:{there.server_address[1]}{path}")
            self.end_headers()

        do_POST = do_GET

    asked = []
    here = ThreadingHTTPServer(("127.0.0.1", 0), Sends)
    for server in (here, there):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{here.server_address[1]}/v1"
    try:
        # Python 3.10 does not follow a 308.
        assert list_models(_choice(address), key=KEY) in ((("a",), ()) if status == 308
                                                          else (("a",),))
        with pytest.raises(StudyError) as caught:
            _ask(address, {"Authorization": f"Bearer {KEY}"})
    finally:
        for server in (here, there):
            server.shutdown()
            server.server_close()
    # Not "refused the key", which the one it leads to may well say.
    assert caught.value.refusal.code == "environment.model.address"
    assert ("sends requests on to another address, at http://localhost:"
            f"{there.server_address[1]}. The key was not sent there.") in str(caught.value)
    assert MARK not in str(caught.value)
    assert asked == [f"Bearer {KEY}"] * 2
    assert len(seen) == 2 if status == 302 else len(seen) <= 1
    assert not any("authorization" in headers for headers in seen)


@pytest.mark.parametrize("body", [b"<html>", b"[" * 40000])
def test_a_reply_that_is_not_json_is_said_not_to_be(body):
    from fastmdxplora.agent.turns import as_json

    with pytest.raises(StudyError, match="not an AI model's reply"):
        as_json(body, ADDRESS)


def test_the_page_refuses_a_broken_key_and_saves_nothing(settings):
    from fastmdxplora.agent.models import model_path
    from fastmdxplora.gui.agent_panel import model_endpoint

    said = model_endpoint({"provider": "compatible", "model": "m", "base_url": ADDRESS,
                           "api_key": f"{KEY}\n{KEY}"})
    assert said["ok"] is False and said["code"] == "environment.credentials.malformed"
    assert MARK not in json.dumps(said)
    assert not model_path().exists()


def test_the_terminal_refuses_a_broken_key_and_saves_nothing(monkeypatch, settings, capsys):
    from fastmdxplora.agent.models import model_path
    from fastmdxplora.cli.main import _choose_model

    answers = iter(["3", ADDRESS, f"{KEY}\t{KEY}"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert _choose_model() == 1
    said = capsys.readouterr().out
    assert "The key given holds a tab" in said and "Nothing is saved." in said
    assert MARK not in said and not model_path().exists()


@pytest.mark.parametrize("character", ["\r", "\u2019"])
def test_zenodo_s_token_is_held_to_the_same(character):
    from fastmdxplora.sharing import ShareRefused, zenodo

    with pytest.raises(ShareRefused) as caught:
        zenodo._call("GET", "http://127.0.0.1:9/api", token=f"{KEY}{character}{KEY}", tries=1)
    assert _unshown(caught).startswith("The Zenodo token holds ")


def test_zenodo_s_answer_quoting_the_token_is_said_without_it(monkeypatch):
    import urllib.error
    import urllib.request
    from io import BytesIO

    from fastmdxplora.sharing import ShareRefused, zenodo

    token = MARK * 6

    def urlopen(request, **_):
        raise urllib.error.HTTPError(request.full_url, 401, "No", {},
                                     BytesIO(f"{'x' * 380} bad token {token}".encode()))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(ShareRefused) as caught:
        zenodo._call("GET", "http://127.0.0.1:9/api", token=token, tries=1)
    assert MARK not in str(caught.value)


def test_a_refused_key_from_the_environment_is_said_to_be_from_there(monkeypatch, settings):
    from fastmdxplora.agent import completion_for, save_choice

    provider = Provider(*[(401, {"error": {"message": "no"}}, {})] * 3)
    try:
        save_choice(_choice(provider.url), key=KEY)
        complete = completion_for()
        with pytest.raises(StudyError) as saved:
            complete("hello")
        monkeypatch.setenv("FASTMDX_MODEL_API_KEY", KEY)
        said = []
        for ask in (lambda: complete("hello"),
                    lambda: complete.turn("s", [{"role": "user", "text": "hi"}], ())):
            with pytest.raises(StudyError) as caught:
                ask()
            said.append(str(caught.value))
    finally:
        provider.close()
    first = ("The key used is the one in FASTMDX_MODEL_API_KEY, which is used before a saved "
             "one: change it there, or unset it.")
    assert first not in str(saved.value) and all(first in one for one in said)


def test_null_saved_as_the_key_is_no_key(settings):
    from fastmdxplora.agent import completion_for, save_choice
    from fastmdxplora.agent.models import model_path

    provider = Provider({"choices": [{"message": {"content": "hi"}}]})
    try:
        save_choice(_choice(provider.url), key=KEY)
        record = json.loads(model_path().read_text())
        record["api_key"] = None
        model_path().write_text(json.dumps(record))
        assert completion_for()("hello") == "hi"
    finally:
        provider.close()
    # A server of one's own is asked without one, not with the word None.
    assert "authorization" not in provider.seen[0]["headers"]


@pytest.mark.parametrize("pasted, saved", [
    ([f"{KEY}\n{MARK}rest\n"], False), ([f"{KEY}\n{MARK}rest"], False),
    ([f"\n{KEY}\n"], False), ([f"{KEY}\n", f"{MARK}rest\n"], False),
    ([f"{KEY}\r\n"], True), ([f"{KEY}\n \n"], True), ([f"{KEY}\n"], True)])
def test_a_key_pasted_on_two_lines_in_a_terminal_is_not_saved(tmp_path, pasted, saved):
    """The first line was saved over a good key and the second taken for the
    AI model's name. A real terminal, since only one holds a paste."""
    pty = pytest.importorskip("pty")
    import os
    import subprocess
    import sys
    import time

    env = {**os.environ, "FASTMDXPLORA_CONFIG_DIR": str(tmp_path), "TERM": "dumb"}
    env.pop("FASTMDX_MODEL_API_KEY", None)
    ours, theirs = pty.openpty()
    run = subprocess.Popen(
        [sys.executable, "-c", "from fastmdxplora.cli.main import _choose_model as c; "
                               "raise SystemExit(c())"],
        stdin=theirs, stdout=theirs, stderr=theirs, env=env, close_fds=True)
    os.close(theirs)
    said = b""

    def until(words):
        nonlocal said
        end = time.monotonic() + 60
        while words not in said and time.monotonic() < end:
            try:
                said += os.read(ours, 4096)
            except OSError:
                break
        assert words in said, said

    try:
        until(b"> ")
        os.write(ours, b"3\n")
        until(b"Base URL: ")
        os.write(ours, ADDRESS.encode() + b"\n")
        until(b"instead):")
        said = b""  # the menu's examples say "AI model: " too
        for piece in pasted:
            os.write(ours, piece.encode())
            time.sleep(0.12)  # as over a slow connection
        if saved:
            until(b"AI model: ")
            os.write(ours, b"m\n")
            until(b"Key saved there")
        else:
            until(b"Nothing is saved")
        assert run.wait(30) == (0 if saved else 1)
    finally:
        run.kill()
        os.close(ours)
    files = [json.loads(path.read_text()) for path in tmp_path.rglob("*.json")]
    assert [one.get("api_key") for one in files] == ([KEY] if saved else [])


def test_zenodo_s_token_is_sent_without_its_line_s_end(monkeypatch):
    import urllib.request

    from fastmdxplora.sharing import zenodo

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self):
            return b"{}"

    sent = []
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda request, **_: sent.append(request) or Answer())
    zenodo._call("GET", "http://127.0.0.1:9/api", token=KEY + "\n")
    assert sent[0].get_header("Authorization") == f"Bearer {KEY}"
