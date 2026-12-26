"""What an AI provider or Zenodo answers, read whole and shown safely.

A server that gives a status's name as its error and the reason beside it was
said to have answered "Bad Request" alone; an error field sent empty beside a
reply ended the reply; and a key was left out, or sent elsewhere, where a
server moved a page.
"""

from __future__ import annotations

import json
import runpy
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from fastmdxplora.agent.turns import _no_credit, _Said, opened, refused
from fastmdxplora.credentials import sendable
from fastmdxplora.refusals import StudyError
from tests.test_the_agent_replies_by_tool_calls import Provider

KEY = "sk-made-up-Zq7Zq7-0123456789"
ROOT = Path(__file__).resolve().parents[1]


def _refused(answer, status=400):
    return str(refused("OpenAI", status, json.dumps(answer), "http://127.0.0.1:9/v1", "m"))


@pytest.mark.parametrize("answer, shown", [
    ({"error": "Bad Request", "message": "n_ctx is 4096"}, "Bad Request: n_ctx is 4096"),
    ({"error": "The prompt is too long for this one.", "message": "Bad Request."},
     "Bad Request: The prompt is too long for this one."),
    ({"error": "Internal Server Error", "message": "CUDA out of memory"},
     "Internal Server Error: CUDA out of memory"),
    ({"error": "Bad Request", "message": "Bad Request: n_ctx is 4096"},
     "Bad Request: n_ctx is 4096"),
    ({"error": "Bad Request", "message": "Bad Request"}, "Bad Request"),
    ({"error": {"type": "x"}, "message": "n_ctx is 4096"}, "n_ctx is 4096"),
    ({"error": "Bad Request"}, "Bad Request")])
def test_the_reason_beside_an_error_is_said(answer, shown):
    assert _refused(answer).endswith(f": {shown}")


@pytest.mark.parametrize("answer", [
    {"error": "Out", "code": "insufficient_quota"},
    {"error": {"type": "exceeded_current_quota_error", "message": "suspended"}},
    {"error": "Error", "message": "Your credit balance is too low to do this."},
    {"error": "Your credit balance is too low", "message": "Please visit the billing page to "
     "top up the account that this key belongs to."}])
def test_an_account_with_no_credit_is_known_by_what_is_beside_the_error(answer):
    assert _no_credit(429, _Said.of(json.dumps(answer)))
    assert "has no credit left" in _refused(answer, 429)


def _streamed(*events):
    from fastmdxplora.agent import ModelChoice
    from fastmdxplora.agent.models import completion_for

    provider = Provider(list(events))
    try:
        return completion_for(ModelChoice("compatible", "m", provider.url))(
            "hello", lambda _: None)
    finally:
        provider.close()


@pytest.fixture()
def settings(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "settings"))


def _part(text, **more):
    return {"choices": [{"delta": {"content": text}}], **more}


def test_an_error_field_with_nothing_in_it_does_not_end_a_reply(settings):
    empty = {"message": None, "code": None}
    assert _streamed(_part("one "), _part("two", error=empty)) == "one two"
    with pytest.raises(StudyError):
        _streamed(_part("one "), _part("two", error={"message": None, "code": "overloaded"}))
    # Alone, it ends one: what came before is not the whole reply.
    with pytest.raises(StudyError):
        _streamed(_part("one "), {"error": {"message": "", "code": None}})


def test_a_missing_ai_model_is_known_from_the_shorter_of_two_sentences():
    said = _refused({"error": "Model Not Exist",
                     "message": "See the provider's own pages for the list of names."})
    assert "has no AI model 'm'" in said


def test_a_server_whose_name_cannot_be_looked_up_is_said_to_be_that():
    from fastmdxplora.credentials import usable_address

    for host in ("a..b", "a" * 64):
        with pytest.raises(StudyError, match="names no server that can be read"):
            usable_address(f"http://{host}:11434/v1")


@pytest.mark.parametrize("error", [
    {"error": {"code": "402", "message": "Pay"}}, {"error": {"code": 402, "message": "Pay"}},
    {"error": "Pay", "code": "402"}])
def test_a_streamed_402_is_no_credit_however_it_is_written(settings, error):
    with pytest.raises(StudyError) as caught:
        _streamed(_part("one "), error)
    assert caught.value.refusal.code == "environment.credentials.no_credit"


@pytest.mark.parametrize("sent, shown", [
    ("\x1b[31mred\x1b[0m", "red"), ("\x1b]0;title\x07after", "after"),
    ("\x1b]8;;http://x\x1b\\link", "link"), ("a\rb\x9b2Jc\x00", "ab2Jc"),
    ("one\ntwo\tthree", "one\ntwo\tthree"), ("half \ud83d.", "half \ufffd."),
    ("\u202eevil", "evil"), ("caf\u00e9 \U0001f600", "caf\u00e9 \U0001f600"),
    ("key sk-made-\x1b[0mup-Zq7Zq7-0123456789", "key [key]")])
@pytest.mark.parametrize("held", [lambda text: {"error": {"message": text}}, lambda text: text])
def test_what_a_provider_says_moves_no_terminal_and_can_be_written_out(sent, shown, held):
    answer = held(sent)
    said = _Said.of(answer if isinstance(answer, str) else json.dumps(answer), [KEY]).shown
    assert said == shown
    said.encode("utf-8")


class Moved:
    """Answers at ``moved`` what is asked with the key, and sends what is
    asked elsewhere on to ``location``."""

    def __init__(self, location=None, answer=None):
        self.seen: list[tuple[str, str, str | None]] = []
        held = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                if self.headers.get("content-length"):
                    self.rfile.read(int(self.headers["content-length"]))
                key = self.headers.get("authorization")
                held.seen.append((self.command, self.path, key))
                body = json.dumps(answer or {"data": [{"id": "a"}, {"id": "b\x1b[2J"}]}).encode()
                if location is None or self.path == "/moved":
                    self.send_response(200 if key else 401)
                else:
                    self.send_response(302)
                    self.send_header("location", location)
                    body = b""
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_POST = do_GET

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


def test_a_list_moved_on_its_own_server_is_read_there_with_the_key(settings):
    from fastmdxplora.agent import ModelChoice
    from fastmdxplora.agent.models import list_models

    with Moved("/moved") as server:
        found = list_models(ModelChoice("compatible", "m", server.url), key=KEY)
        # A name that would move a terminal is no name to choose.
        assert found == ("a",)
        assert server.seen[-1] == ("GET", "/moved", f"Bearer {KEY}")


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_zenodo_s_token_goes_to_zenodo_alone(method):
    from fastmdxplora.sharing.zenodo import ShareRefused, _call

    body = {} if method == "POST" else None
    with Moved("/moved", {"id": 1}) as zenodo:
        assert _call(method, zenodo.url + "/api", token=KEY, body=body, tries=1) == {"id": 1}
        assert zenodo.seen[-1] == ("GET", "/moved", f"Bearer {KEY}")
    with Moved() as elsewhere, Moved(f"http://localhost:{elsewhere.port}/x") as zenodo:
        with pytest.raises(ShareRefused):
            _call(method, zenodo.url + "/api", token=KEY, body=body, tries=1)
        assert zenodo.seen == [(method, "/api", f"Bearer {KEY}")]
        assert elsewhere.seen == [("GET", "/x", None)]


def test_a_redirect_that_cannot_be_read_is_not_said_of_the_key():
    with Moved("http://127.0.0.1:notaport/x") as server:
        with pytest.raises(StudyError) as caught:
            opened(server.url, b"{}", {"Authorization": f"Bearer {KEY}"}, 10)
    said = str(caught.value)
    assert "sends requests on to another address, which cannot be read" in said
    assert "Give both again" not in said and "Zq7Zq7" not in said


@pytest.mark.parametrize("given", [f"APIKEY={KEY}", f"token = {KEY}", f"export MYTOKEN={KEY}"])
def test_a_variable_s_name_before_a_key_is_said_whatever_the_name(given):
    with pytest.raises(StudyError, match="starts with a variable's name"):
        sendable(given, named="the key given")
    for key in ("abcKEY=", "abctoken==", KEY):
        assert sendable(key, named="the key given") == key


def test_charmm36m_s_remedy_says_charmm36_is_not_it():
    from fastmdxplora.config.loader import ConfigError, validate_config
    from fastmdxplora.remedies import remedy_for

    def fix(value):
        with pytest.raises(ConfigError) as caught:
            validate_config({"systems": [{"system": "1L2Y"}], "setup": {"forcefield": value}})
        return remedy_for(caught.value.refusal).fix

    assert "`charmm36` here is a release without the CHARMM36m" in fix("charmm36m")
    assert "CHARMM36m" not in fix("charmm-36") + fix("opls")
    from fastmdxplora.refusals import refusal_of

    swept = refusal_of(ConfigError("No.", code="config.option.not_permitted", context="sweep",
                                   option="sweep.setup.forcefield", given="charmm36m",
                                   permitted=["charmm36"]))
    assert "without the CHARMM36m" in remedy_for(swept).fix


def test_no_script_says_a_key_it_cannot_send(monkeypatch):
    broken = f"{KEY}\n{KEY}"
    monkeypatch.setenv("ANTHROPIC_API_KEY", broken)
    measure = runpy.run_path(str(ROOT / "scripts" / "measure_nli.py"))
    with pytest.raises(StudyError) as caught:
        measure["complete"]("hello")
    assert "Zq7Zq7" not in str(caught.value)
    api = runpy.run_path(str(ROOT / "scripts" / "cla_co_authors.py"))["Api"]
    with pytest.raises(SystemExit) as stopped:
        api(broken)
    assert "Zq7Zq7" not in str(stopped.value)
    with Moved(answer={"ok": 1}) as github:
        assert api(f"{KEY}\n", github.url + "/").call("GET", "user") == (200, {"ok": 1})
        assert github.seen == [("GET", "/user", f"Bearer {KEY}")]


@pytest.mark.parametrize("ask", ["complete", "stream", "turn"])
def test_a_server_of_one_s_own_is_asked_without_a_key_where_none_was_given(settings, ask):
    """The page says to leave the key blank for one; the Agent then refused
    to ask it."""
    from fastmdxplora.agent import ModelChoice
    from fastmdxplora.agent.models import completion_for

    reply = {"choices": [{"message": {"content": "hi"}, "delta": {"content": "hi"}}]}
    closed = (401, {"error": {"message": "Invalid API Key"}}, {})
    provider = Provider([reply] if ask == "stream" else reply, closed)
    try:
        complete = completion_for(ModelChoice("compatible", "m", provider.url))

        def asked():
            if ask == "turn":
                return complete.turn("s", [{"role": "user", "text": "hi"}], ()).text
            return complete("hello", *([lambda _: None] if ask == "stream" else []))

        assert asked() == "hi"
        with pytest.raises(StudyError) as caught:
            asked()
    finally:
        provider.close()
    assert "authorization" not in provider.seen[0]["headers"]
    assert caught.value.refusal.code == "environment.credentials.absent"
    assert ("takes no request without a key, and none is saved or set in "
            "FASTMDX_MODEL_API_KEY (401)") in str(caught.value)


def test_a_request_refused_for_another_reason_is_not_said_to_want_a_key():
    said = refused("Other (any OpenAI-compatible server)", 403,
                   json.dumps({"error": "origin not allowed"}), "http://127.0.0.1:9/v1", "m",
                   without_key=True)
    assert said.refusal.code == "environment.service.unusable_response"
    assert "It said: origin not allowed" in str(said) and "takes no request" not in str(said)
