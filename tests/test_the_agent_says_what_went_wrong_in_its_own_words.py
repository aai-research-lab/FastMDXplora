"""A provider's refusal is said in words a person can act on.

A key refused, an AI model the provider has not got (retired, as a saved
`gpt-5` is, #105), a rate limit and the provider's own failure all
read "refused the request (N)" followed by the provider's raw answer. Each
now says what happened and what to do, with the provider's own words after.
"""

from __future__ import annotations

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
    assert "is limiting the requests for this key (429), still after 4 tries" in str(refused)
    assert "check the account's quota and billing" in str(refused)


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
