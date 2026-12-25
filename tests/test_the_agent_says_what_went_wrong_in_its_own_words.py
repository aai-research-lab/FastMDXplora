"""A provider's refusal is said in words a person can act on.

A key refused, an AI model the provider has not got (retired, as a saved
`gpt-5` is, #105), a rate limit and the provider's own failure all
read "refused the request (N)" followed by the provider's raw answer. Each
now says what happened and what to do, with the provider's own words after.
"""

from __future__ import annotations

import json

import pytest

from fastmdxplora.refusals import StudyError, code_for
from fastmdxplora.agent import turns
from tests.test_the_agent_replies_by_tool_calls import Provider, ask


@pytest.fixture
def waits(monkeypatch):
    """The waits between tries, taken rather than slept."""
    waited: list[float] = []
    monkeypatch.setattr(turns, "_sleep", waited.append)
    return waited

OPENAI_NO_MODEL = {"error": {"message": "The model `gpt-5` does not exist or you do not "
                                        "have access to it.", "type": "invalid_request_error",
                             "code": "model_not_found"}}
ANTHROPIC_NO_MODEL = {"type": "error", "error": {"type": "not_found_error",
                                                 "message": "model: claude-opus-4-1"}}


def _refused(*replies, shape="blocks"):
    provider = Provider(*replies)
    try:
        with pytest.raises(StudyError) as caught:
            ask(provider, shape, tools=())
    finally:
        provider.close()
    return caught.value


def test_the_new_codes_are_registered():
    assert code_for("environment.model.unknown").detail_keys == ("url", "model")
    assert code_for("environment.credentials.refused").detail_keys == ("url",)


@pytest.mark.parametrize("status", [401, 403])
def test_a_key_refused_says_to_give_another(waits, status):
    refused = _refused((status, {"error": "invalid x-api-key"}, {}))
    assert refused.refusal.code == "environment.credentials.refused"
    assert str(refused).startswith(f"The provider refused the key ({status}): the key is not "
                                   "one it accepts, or it has no access to the AI model chosen. "
                                   "Give another key, or choose another AI model, in the "
                                   "Agent's settings or with `fastmdx agent model`.")
    assert "invalid x-api-key" in str(refused)
    assert "sk-test" not in str(refused)


@pytest.mark.parametrize("body, shape", [(OPENAI_NO_MODEL, "chat"),
                                         (ANTHROPIC_NO_MODEL, "blocks")])
def test_an_ai_model_the_provider_has_not_got_is_said_retired_or_renamed(waits, body, shape):
    refused = _refused((404, body, {}), shape=shape)
    assert refused.refusal.code == "environment.model.unknown"
    assert refused.refusal.details["model"] == "an-ai-model"
    assert str(refused).startswith("The provider has no AI model 'an-ai-model' for this key "
                                   "(404): it may have been retired or renamed. Choose another "
                                   "in the Agent's settings or with `fastmdx agent model`")


def test_an_address_with_nothing_there_says_to_check_it(waits):
    refused = _refused((404, {"detail": "Not Found"}, {}), shape="chat")
    assert refused.refusal.code == "environment.service.unusable_response"
    assert str(refused).startswith("No AI model's endpoint is at ")
    assert "Check the address: an OpenAI-compatible server's usually ends in /v1." in str(
        refused)


def test_a_site_s_page_naming_models_is_not_taken_for_an_ai_model_refused():
    from fastmdxplora.agent.turns import refused

    page = refused("OpenAI", 404, "<html><a href='/models'>Models</a> Not Found</html>",
                   "https://example.org/api/chat/completions", "gpt-x")
    assert page.refusal.code == "environment.service.unusable_response"


def test_a_rate_limit_after_every_try_says_to_wait_or_check_the_quota(waits):
    limited = (429, {"error": "rate limited"}, {"retry-after": "0"})
    refused = _refused(limited, limited, limited, limited)
    assert str(refused) == (
        "The provider was sent too many requests, or too much text, in a short time for this "
        "account (429), still after 4 tries. Wait a minute, or as long as it says, and ask "
        "again; if it goes on, check the account's rate limits. The provider said: rate limited")


def test_the_provider_s_own_failure_says_to_ask_later(waits):
    """A 500 is not asked again, so no tries are counted."""
    refused = _refused((500, {"error": "internal"}, {}))
    assert str(refused).startswith("The provider failed on its side (500). Ask again later.")
    overloaded = (529, {"error": "overloaded"}, {"retry-after": "0"})
    refused = _refused(overloaded, overloaded, overloaded, overloaded)
    assert str(refused).startswith("The provider failed on its side (529), still after 4 "
                                   "tries. Ask again later.")


def test_another_refusal_is_said_as_the_provider_said_it(waits):
    refused = _refused((400, {"error": "max_tokens too large"}, {}))
    assert str(refused).startswith("The provider refused the request (400): ")
    assert "max_tokens too large" in str(refused)


def test_a_plain_completion_says_it_too(monkeypatch, tmp_path):
    """The Agent's other way of asking (a completion without tools)."""
    import urllib.error
    import urllib.request
    from io import BytesIO

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    from fastmdxplora.agent import ModelChoice, completion_for, save_choice

    save_choice(ModelChoice("compatible", "gpt-5", "http://127.0.0.1:9/v1"), key="sk-x")

    def urlopen(request, *args, **kwargs):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {},
                                     BytesIO(b'{"error": {"code": "model_not_found"}}'))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(StudyError) as caught:
        completion_for()("hello")
    assert caught.value.refusal.code == "environment.model.unknown"
    assert str(caught.value).startswith("The server at 127.0.0.1:9 has no AI model 'gpt-5' "
                                        "(404)")


def test_a_server_of_one_s_own_is_named_by_its_address():
    """Not "Other (any OpenAI-compatible server)" three times over, and no
    list to choose from that such a server does not give."""
    from fastmdxplora.agent.turns import refused

    label = "Other (any OpenAI-compatible server)"
    gone = refused(label, 404, '{"error":"model \\"llama9\\" not found, try pulling it first"}',
                   "http://127.0.0.1:11434/v1/chat/completions", "llama9")
    assert str(gone).startswith("The server at 127.0.0.1:11434 has no AI model 'llama9' (404): "
                                "it is not there under that name, or not loaded (a local server "
                                "may need it pulled first). Give another name in the Agent's "
                                "settings or with `fastmdx agent model`. It said: ")
    assert label not in str(gone) and "list" not in str(gone)
    key = refused(label, 401, '{"error":"bad key"}', "http://127.0.0.1:8000/v1/x", "m")
    assert str(key).startswith("The server at 127.0.0.1:8000 refused the key (401)")
    assert label not in str(key)


def test_a_name_and_password_in_the_address_are_not_said():
    from fastmdxplora.agent.turns import refused

    said = refused("Other (any OpenAI-compatible server)", 401, "{}",
                   "http://bob:secret@h.example:8000/v1/chat/completions", "m")
    assert str(said).startswith("The server at h.example:8000 refused the key (401)")
    assert "secret" not in str(said).split(" It said")[0]


def _openai(code: str, kind: str = "insufficient_quota") -> dict:
    """OpenAI's shape. The message comes first and may be long, so the code
    can lie past the part of the answer that is shown."""
    return {"error": {"message": "You have reached a limit. " * 20, "type": kind,
                      "param": None, "code": code}}


NO_CREDIT = [
    (429, _openai("insufficient_quota")),
    (429, _openai("credit_balance_exhausted")),
    (429, _openai("organization_spend_limit_exceeded")),
    (429, _openai("organization_usage_limit_exceeded")),
    # Shaped like a key, so redacted where it is shown; read before that.
    (429, _openai("api_key_spend_limit_exceeded", "limit_error")),
    (400, {"type": "error", "error": {
        "type": "invalid_request_error",
        "message": "You have reached your specified API usage limits. You will regain access "
                   "on 2027-01-01 at 00:00 UTC."}}),
    (429, {"type": "error", "error": {
        "type": "rate_limit_error", "message": "This request would exceed your limit.",
        "details": {"error_code": "enforced_spend_limit_reached"}}}),
    (400, {"type": "error", "error": {
        "type": "invalid_request_error",
        "message": "Your credit balance is too low to access the Anthropic API."}}),
    (402, {"type": "error", "error": {"type": "billing_error", "message": "Billing."}}),
    (402, {"error": {"message": "Insufficient Balance"}}),
    (403, {"error": {"code": 403, "message": "Limit reached", "metadata": {
        "limit_source": "openrouter_key_limit"}}}),
]


@pytest.mark.parametrize("status, body", NO_CREDIT)
@pytest.mark.parametrize("shape", ["blocks", "chat"])
def test_an_account_with_no_credit_is_said_so_and_asked_once(waits, status, body, shape):
    """OpenAI: "Retrying billing, spend, or quota errors won't restore API
    access." It was asked four times and said to be a rate limit."""
    refused = _refused((status, body, {}), shape=shape)
    assert waits == []
    assert refused.refusal.code == "environment.credentials.no_credit"
    assert str(refused).startswith(
        "The account this key belongs to at The provider has no credit left, or has reached "
        f"a spending limit ({status}). The key itself is not the problem. Add credit or raise "
        "the limit in that account, or ask whoever owns it; or give a key from another "
        "account or provider")


def test_a_rate_limit_is_still_asked_again(waits):
    slow = _openai("slow_down", "rate_limit_error")
    limited = (429, slow, {"retry-after": "3"})
    refused = _refused(limited, limited, limited, limited, shape="chat")
    assert waits == [3.0, 3.0, 3.0]
    assert "was sent too many requests" in str(refused)


@pytest.mark.parametrize("status, error", [
    (403, {"code": "unsupported_country_region_territory",
           "message": "Country, region, or territory not supported"}),
    (400, {"message": "User location is not supported for the API use."}),
    (400, None),
])
def test_a_country_not_served_is_not_said_a_refused_key(waits, status, error):
    # Sent in a list, as some servers send an error.
    body = {"error": error} if error else [{"error": {
        "message": "User location is not supported for the API use."}}]
    refused = _refused((status, body, {}), shape="chat")
    assert "[" not in str(refused)
    # The key's code: no other case of an evaluation could be answered.
    assert refused.refusal.code == "environment.credentials.refused"
    assert str(refused).startswith(f"The provider does not answer from this country or region "
                                   f"({status}), and another key will not change that. Choose "
                                   "another provider")


@pytest.mark.parametrize("status, error", [
    (403, {"code": 403, "message": "Your chosen model requires moderation and your input was "
                                   "flagged"}),
    (400, {"code": "invalid_prompt", "message": "Invalid prompt: your prompt was flagged"}),
])
def test_a_text_a_content_check_refused_is_not_said_a_refused_key(waits, status, error):
    refused = _refused((status, {"error": error}, {}), shape="chat")
    assert refused.refusal.code == "environment.service.unusable_response"
    assert str(refused).startswith(f"The automatic content check at The provider refused this "
                                   f"text ({status}). It can happen with ordinary scientific "
                                   "text, and is not about your key. Reword what you asked")


def test_a_key_flagged_is_still_said_a_refused_key(waits):
    refused = _refused((403, {"error": {"message": "Your API key has been flagged and "
                                                   "disabled"}}, {}), shape="chat")
    assert refused.refusal.code == "environment.credentials.refused"


@pytest.mark.parametrize("message", [
    "Model Not Exist", "gpt-4.1-nano is not a valid model ID",
    "The model `gpt-4.1-nano` does not exist."])
def test_a_wrong_name_answered_with_a_400_is_said_one(message):
    said = turns.refused("OpenAI", 400, json.dumps({"error": {"message": message}}),
                         "https://api.example/v1/chat/completions", "gpt-4.1-nano")
    assert said.refusal.code == "environment.model.unknown"


@pytest.mark.parametrize("answer", [
    {"error": {"message": "max_tokens is too large for this model"}},
    {"error": {"message": "This model's maximum context length is 8192"}},
    # A server's validation error quotes the request back.
    {"detail": [{"msg": "bad role", "input": {"content": "why does it say the model file does "
                                              "not exist, and your credit balance is too low"}}]},
    {"error": {"message": "bad request: {'content': 'my model does not exist, does not "
                          "support insufficient_quota'}"}},
])
def test_a_400_that_only_mentions_these_words_is_said_as_it_was(waits, answer):
    refused = _refused((400, answer, {}), shape="chat")
    assert refused.refusal.code == "environment.service.unusable_response"
    assert str(refused).startswith("The provider refused the request (400): ")


def test_a_request_too_large_for_the_account_is_not_asked_again(waits):
    refused = _refused((429, {"error": {
        "message": "Request too large for m on tokens per min (TPM): Limit 30000, Requested "
                   "46000.", "code": "rate_limit_exceeded"}}, {}), shape="chat")
    assert waits == []
    assert str(refused).startswith("This request is larger than the account may send to The "
                                   "provider in a minute (429), so waiting does not help.")


def test_credit_held_by_requests_still_answered_is_waited_for(waits):
    held = {"error": {"code": 402, "message": "In flight.", "metadata": {
        "limit_source": "openrouter_in_flight_budget"}}}
    refused = _refused(*[(402, held, {"retry-after": "2"})] * 4, shape="chat")
    assert waits == [2.0, 2.0, 2.0]
    assert refused.refusal.code == "environment.service.unusable_response"
    assert "is still answering other requests for this account" in str(refused)
    waits.clear()
    _refused((402, held, {}), shape="chat")
    assert waits == []


def test_only_the_provider_s_sentence_is_shown_where_it_gives_one(waits):
    refused = _refused((400, {"error": {"message": "max_tokens too large", "param": None}},
                        {}), shape="chat")
    assert str(refused) == "The provider refused the request (400): max_tokens too large"


def test_what_the_provider_behind_a_router_said_is_shown_and_not_taken_as_one_s_own(waits):
    """OpenRouter's own sentence is only that the provider failed."""
    behind = json.dumps({"error": {"message": "max_tokens: 9000 > 8192, sk-test-0123456789abc",
                                   "code": "insufficient_quota"}})
    refused = _refused((400, {"error": {"message": "Provider returned error", "code": 400,
                                        "metadata": {"raw": behind}}}, {}), shape="chat")
    assert refused.refusal.code == "environment.service.unusable_response"
    assert str(refused) == ("The provider refused the request (400): Provider returned error "
                            "(max_tokens: 9000 > 8192, [key])")


def test_a_key_quoted_late_by_the_provider_behind_a_router_is_not_shown_in_part():
    """Of a shape not known, so only the key itself, whole, is found."""
    key = "xai-" + "Ab3" * 27
    behind = json.dumps({"error": {"message": "x" * 320 + key}})
    body = {"error": {"message": "Provider returned error", "metadata": {"raw": behind}}}
    said = turns.refused("OpenAI", 400, json.dumps(body), "https://api.example/v1", "a-model",
                         [f"Bearer {key}"])
    assert "Ab3" not in str(said) and "[key]" in str(said)
    with pytest.raises(StudyError) as caught:
        turns.stop_on_an_error(body, "u", [f"Bearer {key}"])
    assert "Ab3" not in str(caught.value)


def test_a_short_name_is_not_found_inside_another_word():
    said = turns.refused("OpenAI", 400, '{"error": {"message": "The param does not exist"}}',
                         "https://api.example/v1", "m")
    assert said.refusal.code == "environment.service.unusable_response"


def test_a_connection_lost_while_the_refusal_is_read_still_says_its_status():
    import urllib.error

    class Lost:
        def read(self, *_):
            raise ConnectionResetError
        def close(self):
            pass

    error = urllib.error.HTTPError("https://api.example", 401, "No", {}, Lost())
    assert turns.answer_of(error) == ""


CUT_OFF = {"choices": [{"delta": {"content": ""}, "finish_reason": "error"}],
           "error": {"code": 502, "message": "x" * 385 + " gsk_0123456789abcdef"}}


def _stream(*events):
    return [f"data: {json.dumps(event)}\n".encode() for event in events]


def test_an_error_in_a_stream_is_raised_with_no_key_in_it():
    """Passed over beside a choice, it left a reply cut off taken as
    finished; and the key, of a shape not known, was said whole or cut."""
    from fastmdxplora.agent import models

    text = {"choices": [{"delta": {"content": "Hel"}}]}
    secrets = ["Bearer gsk_0123456789abcdef"]
    for read in (lambda: turns._chat_streamed(_stream(text, CUT_OFF), None, None, "u", secrets),
                 lambda: models._streamed(_stream(text, CUT_OFF), lambda _: None, "u", secrets),
                 lambda: turns._blocks_streamed(_stream({"type": "error", **CUT_OFF}), None,
                                                None, "u", secrets)):
        with pytest.raises(StudyError) as caught:
            read()
        assert "I could not finish: the provider said: " in str(caught.value)
        assert "gsk_" not in str(caught.value)


@pytest.mark.parametrize("code", ["insufficient_quota", 402])
def test_no_credit_part_way_through_a_reply_is_said_so(code):
    with pytest.raises(StudyError) as caught:
        turns._chat_streamed(_stream({"error": {"code": code, "message": "Out."}}), None,
                             None, "u")
    assert caught.value.refusal.code == "environment.credentials.no_credit"
    assert str(caught.value).startswith("I could not finish: the provider said: Out. Add "
                                        "credit in the account this key belongs to")


def test_a_key_quoted_far_into_the_answer_is_redacted_where_it_is_cut(waits):
    """Redacted before it is cut: a key across the cut was left half said."""
    body = {"error": {"message": "x" * 365 + " sk-test-0123456789abcdef"}}
    refused = _refused((400, body, {}), shape="chat")
    assert "sk-test" not in str(refused)


def test_a_plain_completion_asks_an_account_with_no_credit_once(monkeypatch, tmp_path, waits):
    import urllib.error
    import urllib.request
    from io import BytesIO

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    from fastmdxplora.agent import ModelChoice, completion_for, save_choice

    save_choice(ModelChoice("compatible", "m", "http://127.0.0.1:9/v1"), key="sk-x")
    asked = []

    def urlopen(request, *args, **kwargs):
        asked.append(request)
        raise urllib.error.HTTPError(
            request.full_url, 429, "Too Many Requests", {},
            BytesIO(json.dumps(_openai("insufficient_quota")).encode()))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(StudyError) as caught:
        completion_for()("hello")
    assert len(asked) == 1 and waits == []
    assert caught.value.refusal.code == "environment.credentials.no_credit"
    assert str(caught.value).startswith("The account this key belongs to at 127.0.0.1:9 has")
