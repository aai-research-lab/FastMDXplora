"""A provider with an address of its own is asked there and nowhere else.

Found in review (12-19): an OpenAI-compatible server saved on the Agent's
settings, then OpenAI chosen with a key, saved the choice with the server's
address still in it, so every request sent the OpenAI key to that server.
The page sent the address field whatever the provider; the server stored it;
a choice read it before the provider's own address.
"""

from __future__ import annotations

import json
import urllib.request

import pytest

OPENAI = "https://api.openai.com/v1/chat/completions"
LOCAL = "http://localhost:11434/v1"


@pytest.fixture
def config(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "config"))
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "FASTMDX_MODEL_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    import fastmdxplora.agent.models as models

    monkeypatch.setattr(models, "list_models", lambda choice, **kw: ())
    return models


def test_the_page_saves_no_address_for_a_provider_with_its_own(config):
    from fastmdxplora.gui.agent_panel import model_endpoint

    assert model_endpoint({"provider": "compatible", "model": "llama3.1",
                           "base_url": LOCAL, "api_key": ""})["ok"]
    said = model_endpoint({"provider": "openai", "model": "gpt-6.2-sol",
                           "base_url": LOCAL, "api_key": "sk-openai"})
    assert said["ok"] and "base_url" not in said["current"]
    record = json.loads(config.model_path().read_text())
    assert "base_url" not in record and record["api_key"] == "sk-openai"
    assert config.load_choice().url == OPENAI


def test_a_choice_of_a_provider_with_its_own_address_is_saved_without_another(config):
    from fastmdxplora.agent.models import ModelChoice, save_choice

    for provider in ("openai", "anthropic"):
        save_choice(ModelChoice(provider, "x", LOCAL), key="sk")
        record = json.loads(config.model_path().read_text())
        assert "base_url" not in record, provider
        assert config.load_choice().url != LOCAL + "/chat/completions"
    save_choice(ModelChoice("compatible", "llama3.1", LOCAL))
    assert json.loads(config.model_path().read_text())["base_url"] == LOCAL
    assert config.load_choice().url == LOCAL + "/chat/completions"


def test_a_record_saved_with_another_server_s_address_sends_the_key_to_the_provider(
        config, monkeypatch):
    from fastmdxplora.agent.models import _key_for, completion_for, stored_key

    path = config.model_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"provider": "openai", "model": "gpt-6.2-sol",
                                "base_url": LOCAL, "api_key": "sk-openai"}))
    choice = config.load_choice()
    assert choice.base_url == "" and choice.url == OPENAI
    assert _key_for(choice) == "sk-openai" and stored_key(choice) == "sk-openai"

    sent = []

    def opened(request, timeout=None):
        sent.append((request.full_url, request.get_header("Authorization")))
        raise OSError("not sent anywhere in this test")

    monkeypatch.setattr(urllib.request, "urlopen", opened)
    with pytest.raises(Exception):  # noqa: B017 - what was sent is the check
        completion_for(choice)("hello")
    assert sent and all(url == OPENAI for url, _ in sent)
    assert all(auth == "Bearer sk-openai" for _, auth in sent)


def test_the_page_sends_no_address_once_another_provider_is_chosen(config, tmp_path):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    sent = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: sent.append(request.post_data_json)
                    if request.url.endswith("/api/agent/model") and request.post_data
                    else None)
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_function("() => window.FastMDXAgent && "
                                   "document.querySelector('#agent-provider option')")
            page.evaluate("() => window.FastMDXAgent.openSettings()")
            page.select_option("#agent-provider", "compatible")
            page.fill("#agent-base-url", LOCAL)
            page.fill("#agent-model-other", "llama3.1")
            page.click("#agent-save-model")
            page.wait_for_function("() => document.getElementById('agent-model-current')"
                                   ".textContent.includes('llama3.1')")
            page.evaluate("() => window.FastMDXAgent.openSettings()")
            page.select_option("#agent-provider", "openai")
            page.fill("#agent-model-other", "gpt-6.2-sol")
            page.fill("#agent-key", "sk-openai")
            page.click("#agent-save-model")
            page.wait_for_function("() => document.getElementById('agent-model-current')"
                                   ".textContent.includes('gpt-6.2-sol')")
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    saves = [body for body in sent if body and body.get("provider")]
    assert [body["provider"] for body in saves] == ["compatible", "openai"]
    assert saves[0]["base_url"] == LOCAL and saves[1]["base_url"] == ""
    record = json.loads(config.model_path().read_text())
    assert record["provider"] == "openai" and "base_url" not in record
