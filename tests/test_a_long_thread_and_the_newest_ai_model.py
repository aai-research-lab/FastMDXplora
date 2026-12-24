"""A long thread is kept in brief, and the AI model offered first is current.

Two things the Agent was given that went stale. The conversation was cut
to its last 12 turns, so in a long thread the force field settled twenty
turns back was gone; now the turns before those are kept by their first
sentence. And the AI model offered first was written in (`claude-sonnet-4-6`,
`gpt-5`) and stayed there as newer ones came out; now it is the newest of
that family the provider offers, the written one only where it cannot be
asked.
"""

from __future__ import annotations

import json
import types

import pytest


def _thread(turns: int) -> list[dict[str, str]]:
    return [{"role": "user" if n % 2 == 0 else "agent",
             "text": f"Turn {n} said this. And then more {n}."} for n in range(turns)]


def test_the_turns_before_the_last_twelve_are_kept_by_their_first_sentence():
    from fastmdxplora.agent.propose import earlier_in_brief

    brief = earlier_in_brief(_thread(20))
    assert brief.startswith("## Earlier in this conversation\n")
    assert "- Person: Turn 0 said this." in brief
    assert "- Agent: Turn 7 said this." in brief
    assert "And then more" not in brief
    assert "Turn 8 " not in brief
    assert earlier_in_brief(_thread(12)) == ""


def test_a_config_written_is_said_as_one():
    from fastmdxplora.agent.propose import earlier_in_brief

    thread = [{"role": "agent", "text": "Wrote a config:\nsystems:\n- system: 1UBQ"}]
    assert "- Agent: Wrote a config." in earlier_in_brief(thread + _thread(12))


def test_both_ways_of_asking_carry_it():
    from fastmdxplora.agent.conversation import _history
    from fastmdxplora.agent.propose import prompt_for

    thread = _thread(20)
    prompt = prompt_for("and now at 310 K", history=thread)
    assert "## Earlier in this conversation" in prompt
    assert "Agent: Turn 19 said this. And then more 19." in prompt
    turns = _history(thread)
    assert turns[0]["role"] == "user" and "Turn 0 said this." in turns[0]["text"]
    assert len(turns) == 13
    assert turns[-1]["text"] == "Turn 19 said this. And then more 19."


def test_the_page_sends_on_the_turns_kept(monkeypatch, tmp_path):
    import fastmdxplora.agent as agent_module
    from fastmdxplora.gui.agent_panel import propose_endpoint
    from fastmdxplora.refusals import StudyError

    given = {}

    def propose(request, complete, **kw):
        given["history"] = kw["history"]
        raise StudyError("stopped here")

    monkeypatch.setattr(agent_module, "completion_for", lambda *a, **k: object())
    monkeypatch.setattr(agent_module, "propose_config", propose)
    propose_endpoint({"request": "go on", "history": _thread(70)},
                     types.SimpleNamespace(exploration_root=str(tmp_path)))
    assert len(given["history"]) == 60
    assert given["history"][-1]["text"].startswith("Turn 69 ")


@pytest.mark.parametrize("provider, offered, chosen", [
    ("anthropic", ["claude-opus-5-5", "claude-sonnet-5-5", "claude-sonnet-5",
                   "claude-haiku-4-5-20251001", "claude-sonnet-4-6"], "claude-sonnet-5-5"),
    ("anthropic", ["claude-sonnet-4-5-20250929", "claude-sonnet-4-5",
                   "claude-sonnet-4-20250514"], "claude-sonnet-4-5"),
    # None written in: with no `claude-sonnet` listed, the name is typed.
    ("anthropic", ["claude-opus-5-5"], ""),
    ("anthropic", [], ""),
    ("openai", ["gpt-4o", "gpt-5-mini", "gpt-5", "gpt-5.1", "o3"], "gpt-5.1"),
    # The names OpenAI's deprecations page gives (read 19 Dec 2026): gpt-5's
    # replacement is gpt-6.2-sol; -terra and -luna replace mini and nano.
    ("openai", ["gpt-5.1", "gpt-5.6-sol", "gpt-6.1-terra", "gpt-6-luna",
                "gpt-6.2-sol", "gpt-6.2-sol-2026-06-11"], "gpt-6.2-sol"),
    ("openai", ["gpt-6.1-terra", "gpt-6-luna"], ""),
    ("openai", ["gpt-6.2-sol-2026-06-11", "gpt-5.1-2025-11-13"], "gpt-6.2-sol-2026-06-11"),
    ("openai", [], ""),
    ("compatible", ["llama3.1"], ""),
])
def test_the_newest_of_the_default_s_family_is_offered_first(provider, offered, chosen):
    from fastmdxplora.agent.models import default_model

    assert default_model(provider, offered) == chosen


def test_settings_offer_the_newest_once_the_provider_is_asked(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import ModelChoice, save_choice
    from fastmdxplora.gui.agent_panel import model_endpoint

    save_choice(ModelChoice("anthropic", "claude-sonnet-4-6"))
    monkeypatch.setattr(models, "list_models",
                        lambda choice, **kw: ("claude-sonnet-5-5", "claude-sonnet-4-6"))
    said = model_endpoint({})
    anthropic = next(p for p in said["providers"] if p["id"] == "anthropic")
    openai = next(p for p in said["providers"] if p["id"] == "openai")
    assert anthropic["default_model"] == "claude-sonnet-5-5"
    # Nothing written in for OpenAI, and no list asked for it (no choice of
    # it stored): no AI model offered rather than a retired one.
    assert openai["default_model"] == ""
    assert openai["models"] == []


def test_a_stored_key_is_never_sent_to_another_provider(monkeypatch, tmp_path):
    from fastmdxplora.agent.models import ModelChoice, _key_for, save_choice
    from fastmdxplora.refusals import StudyError

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("FASTMDX_MODEL_API_KEY", raising=False)
    path = tmp_path / "model.json"
    save_choice(ModelChoice("anthropic", "claude-sonnet-4-6"), key="sk-ant-mine", path=path)
    assert _key_for(ModelChoice("anthropic", "x"), path) == "sk-ant-mine"
    with pytest.raises(StudyError):
        _key_for(ModelChoice("openai", "gpt-5"), path)
    save_choice(ModelChoice("compatible", "deepseek-chat", "https://api.deepseek.com"),
                key="sk-ds", path=path)
    # Another server is asked without a key: never with this one's.
    assert _key_for(ModelChoice("compatible", "x", "https://openrouter.ai/api/v1"), path) == ""
    assert json.loads(path.read_text())["api_key"] == "sk-ds"


def test_the_command_suggests_the_newest(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    import fastmdxplora.agent.models as models
    from fastmdxplora.cli.main import _choose_model

    monkeypatch.setattr(models, "list_models",
                        lambda choice, **kw: ("claude-sonnet-5-5", "claude-sonnet-4-6"))
    answers = iter(["1", "", "", ""])
    prompts = []

    def answer(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    assert _choose_model() == 0
    assert "AI model [claude-sonnet-5-5]: " in prompts
    from fastmdxplora.agent.models import load_choice

    assert load_choice().model == "claude-sonnet-5-5"


def test_the_command_asks_the_key_first_and_reads_the_list_with_it(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import load_choice
    from fastmdxplora.cli.main import _choose_model

    asked_with = []

    def listed(choice, **kw):
        asked_with.append(kw.get("key"))
        return ("gpt-5.1", "gpt-6.1-terra", "gpt-6.2-sol") if kw.get("key") else ()

    monkeypatch.setattr(models, "list_models", listed)
    answers = iter(["2", "sk-typed", ""])
    prompts = []

    def answer(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    assert _choose_model() == 0
    assert asked_with == ["sk-typed"]
    assert prompts[-1] == "AI model [gpt-6.2-sol]: "
    assert load_choice().model == "gpt-6.2-sol"


def test_with_no_list_the_command_suggests_nothing_and_takes_a_typed_name(
        monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import load_choice
    from fastmdxplora.cli.main import _choose_model

    monkeypatch.setattr(models, "list_models", lambda choice, **kw: ())
    answers = iter(["2", "", ""])
    prompts = []

    def answer(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    assert _choose_model() == 1
    assert prompts[-1] == "AI model: "
    said = capsys.readouterr().out
    assert "There is no key to read OpenAI's list of AI models with" in said
    assert "An AI model name is needed." in said
    assert load_choice() is None

    answers = iter(["2", "", "gpt-6.2-sol"])
    assert _choose_model() == 0
    assert load_choice().model == "gpt-6.2-sol"


def test_the_page_takes_the_newest_listed_for_the_key_given(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import load_choice
    from fastmdxplora.gui.agent_panel import model_endpoint

    asked_with = []

    def listed(choice, **kw):
        asked_with.append(kw.get("key"))
        return ("gpt-5.1", "gpt-6.2-sol") if kw.get("key") == "sk-page" else ()

    monkeypatch.setattr(models, "list_models", listed)
    refused = model_endpoint({"provider": "openai", "model": "", "api_key": ""})
    assert refused["ok"] is False
    assert refused["code"] == "config.option.missing_companion"
    assert "There is no key to read OpenAI's list" in refused["error"]
    assert load_choice() is None

    said = model_endpoint({"provider": "openai", "model": "", "api_key": "sk-page"})
    assert said["ok"] is True
    assert said["current"]["model"] == "gpt-6.2-sol"
    assert load_choice().model == "gpt-6.2-sol"
    assert "sk-page" in asked_with


def test_a_list_is_read_with_the_key_given_before_any_is_stored(monkeypatch, tmp_path):
    import io
    import urllib.request

    from fastmdxplora.agent.models import ModelChoice, list_models

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    sent = []

    class _Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def opened(request, timeout=None):
        sent.append(request.get_header("Authorization"))
        return _Answer(b'{"data": [{"id": "gpt-6.2-sol"}]}')

    monkeypatch.setattr(urllib.request, "urlopen", opened)
    path = tmp_path / "model.json"
    assert list_models(ModelChoice("openai", ""), path=path) == ()
    assert sent == []
    assert list_models(ModelChoice("openai", ""), path=path, key="sk-new") == ("gpt-6.2-sol",)
    assert sent == ["Bearer sk-new"]
    assert not path.exists()


@pytest.mark.parametrize("listed, key, said", [
    ((), "", "There is no key to read OpenAI's list of AI models with"),
    ((), "sk-refused", "OpenAI's list of AI models could not be read (the key refused"),
    (("gpt-6.1-terra", "gpt-6-luna"), "sk-ok", "OpenAI lists no gpt-N, gpt-N.M"),
])
def test_the_page_says_why_none_was_taken(monkeypatch, tmp_path, listed, key, said):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import load_choice
    from fastmdxplora.gui.agent_panel import model_endpoint

    monkeypatch.setattr(models, "list_models", lambda choice, **kw: listed)
    refused = model_endpoint({"provider": "openai", "model": "", "api_key": key})
    assert refused["ok"] is False
    assert refused["error"].startswith(said)
    assert load_choice() is None


def test_a_server_with_no_name_is_refused_without_asking_it(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    import fastmdxplora.agent.models as models
    from fastmdxplora.gui.agent_panel import model_endpoint

    asked = []
    monkeypatch.setattr(models, "list_models",
                        lambda choice, **kw: asked.append(choice) or ("llama3.1",))
    refused = model_endpoint({"provider": "compatible", "model": "",
                              "base_url": "http://127.0.0.1:9/v1"})
    assert refused == {"ok": False, "error": "An AI model name is needed.",
                       "code": "config.option.missing_companion"}
    assert asked == []


def test_a_stored_key_stays_when_the_choice_is_made_again(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import ModelChoice, load_choice, save_choice
    from fastmdxplora.cli.main import _choose_model
    from fastmdxplora.gui.agent_panel import model_endpoint

    save_choice(ModelChoice("openai", "gpt-5"), key="sk-stored")
    asked_with = []

    def listed(choice, **kw):
        asked_with.append(kw.get("key"))
        return ("gpt-6.2-sol",)

    monkeypatch.setattr(models, "list_models", listed)
    answers = iter(["2", "", ""])
    prompts = []

    def answer(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    assert _choose_model() == 0
    said = capsys.readouterr().out
    assert "leave blank to use the one saved" in said
    assert "The key saved before is used." in said
    assert load_choice().model == "gpt-6.2-sol"
    record = json.loads(models.model_path().read_text())
    assert record["api_key"] == "sk-stored"

    # The page's save with the key field empty leaves it saved too.
    assert model_endpoint({"provider": "openai", "model": "gpt-6.2-sol",
                           "api_key": ""})["ok"]
    assert json.loads(models.model_path().read_text())["api_key"] == "sk-stored"
    # A key stored for another provider is not carried over.
    assert model_endpoint({"provider": "anthropic", "model": "claude-sonnet-4-6",
                           "api_key": ""})["ok"]
    assert "api_key" not in json.loads(models.model_path().read_text())


def test_the_page_says_an_empty_name_reads_the_list_and_shows_what_was_saved(
        monkeypatch, tmp_path):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    import fastmdxplora.agent.models as models
    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def listed(choice, **kw):
        if choice.provider != "openai":
            return ()
        key = kw.get("key") or models.stored_key(choice)
        return ("gpt-5.1", "gpt-6.1-terra", "gpt-6.2-sol") if key == "sk-page" else ()

    monkeypatch.setattr(models, "list_models", listed)
    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    note = "#agent-model-other-field .builder-card-note"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_function("() => window.FastMDXAgent && "
                                   "document.querySelector('#agent-provider option')")
            page.evaluate("() => window.FastMDXAgent.openSettings()")
            page.select_option("#agent-provider", "openai")
            before = {"note": page.text_content(note),
                      "typed": page.input_value("#agent-model-other")}
            page.fill("#agent-key", "sk-page")
            page.click("#agent-save-model")
            page.wait_for_function("() => document.getElementById('agent-model-current')"
                                   ".textContent.includes('gpt-6.2-sol')")
            page.evaluate("() => window.FastMDXAgent.openSettings()")
            after = {"model": page.input_value("#agent-model"),
                     "key": page.input_value("#agent-key")}
            # With a list read, the page's own note is back.
            page.select_option("#agent-model", "gpt-5.1")
            page.evaluate("() => { const s = document.getElementById('agent-model');"
                          " s.value = s.options[s.options.length - 1].value;"
                          " s.dispatchEvent(new Event('change')); }")
            listed_note = page.text_content(note)
            page.select_option("#agent-provider", "anthropic")
            page.select_option("#agent-provider", "openai")
            back = page.input_value("#agent-model")
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert before["typed"] == ""
    assert before["note"].startswith("No list read yet. Leave this empty and give the key")
    assert after == {"model": "gpt-6.2-sol", "key": ""}
    assert "The list above is what it reports" in listed_note
    assert back == "gpt-6.2-sol"
    assert json.loads(models.model_path().read_text())["api_key"] == "sk-page"


def test_with_a_key_in_the_environment_the_saved_one_is_said_to_stay_saved(
        monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import ModelChoice, _key_for, load_choice, save_choice
    from fastmdxplora.cli.main import _choose_model

    save_choice(ModelChoice("openai", "gpt-5"), key="sk-saved")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    monkeypatch.setattr(models, "list_models", lambda choice, **kw: ("gpt-6.2-sol",))
    answers = iter(["2", "", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert _choose_model() == 0
    said = capsys.readouterr().out
    assert ("The key saved before stays saved. OPENAI_API_KEY in the environment is "
            "used first while it is set.") in said
    assert "The key saved before is used." not in said
    assert json.loads(models.model_path().read_text())["api_key"] == "sk-saved"
    assert _key_for(load_choice()) == "sk-env"


@pytest.mark.parametrize("typed, env, said", [
    ("sk-new", "", "Key saved there, readable only by you. It is never written into a "
     "study."),
    ("sk-new", "sk-env", "Key saved there, readable only by you. It is never written into "
     "a study. OPENAI_API_KEY in the environment is used first while it is set."),
])
def test_a_key_typed_is_said_saved_and_where_the_environment_comes_first(
        monkeypatch, tmp_path, capsys, typed, env, said):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    if env:
        monkeypatch.setenv("OPENAI_API_KEY", env)
    else:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import ModelChoice, _key_for, load_choice, save_choice
    from fastmdxplora.cli.main import _choose_model

    save_choice(ModelChoice("openai", "gpt-5"), key="sk-old")
    monkeypatch.setattr(models, "list_models", lambda choice, **kw: ("gpt-6.2-sol",))
    answers = iter(["2", typed, ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert _choose_model() == 0
    out = capsys.readouterr().out
    assert said in out and "removed" not in out
    assert json.loads(models.model_path().read_text())["api_key"] == "sk-new"
    assert _key_for(load_choice()) == (env or "sk-new")


def test_another_provider_s_key_is_said_removed(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import ModelChoice, save_choice
    from fastmdxplora.cli.main import _choose_model

    save_choice(ModelChoice("openai", "gpt-5"), key="sk-openai")
    monkeypatch.setattr(models, "list_models", lambda choice, **kw: ())
    answers = iter(["1", "", "claude-sonnet-5-5", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert _choose_model() == 0
    out = capsys.readouterr().out
    assert ("No key saved, and ANTHROPIC_API_KEY is not set: set it, or run `fastmdx "
            "agent model` again with a key, before asking the Agent.") in out
    assert "✓ No key saved" not in out
    assert ("The OpenAI key saved before is removed: one choice and its key are saved "
            "at a time.") in out
    assert "api_key" not in json.loads(models.model_path().read_text())


def test_a_saved_file_that_is_not_a_record_gives_no_key(tmp_path):
    from fastmdxplora.agent.models import ModelChoice, stored_key

    path = tmp_path / "model.json"
    path.write_text('["not", "a", "record"]', encoding="utf-8")
    assert stored_key(ModelChoice("openai", ""), path=path) == ""


def test_a_list_that_raises_is_read_as_no_list(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import load_choice
    from fastmdxplora.cli.main import _choose_model
    from fastmdxplora.gui.agent_panel import model_endpoint

    asked = []

    def broken(choice, **kw):
        asked.append(kw.get("key"))
        raise RuntimeError("the provider answered nonsense")

    monkeypatch.setattr(models, "list_models", broken)
    refused = model_endpoint({"provider": "openai", "model": "", "api_key": "sk-x"})
    assert asked == ["sk-x"]
    assert refused["ok"] is False
    assert refused["code"] == "config.option.missing_companion"
    assert refused["error"].startswith("OpenAI's list of AI models could not be read")
    assert load_choice() is None

    answers = iter(["2", "sk-x", "gpt-6.2-sol"])
    prompts = []

    def answer(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    assert _choose_model() == 0
    assert asked == ["sk-x", "sk-x"]
    assert prompts[-1] == "AI model: "
    assert "OpenAI's list of AI models could not be read" in capsys.readouterr().out
    assert load_choice().model == "gpt-6.2-sol"


def _chosen(monkeypatch, answers, listed=("gpt-6.2-sol",)):
    import fastmdxplora.agent.models as models
    from fastmdxplora.cli.main import _choose_model

    monkeypatch.setattr(models, "list_models", lambda choice, **kw: listed)
    given = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(given))
    return _choose_model()


@pytest.mark.parametrize("env", ["", "sk-env"])
def test_a_dash_for_the_key_removes_the_one_saved(monkeypatch, tmp_path, capsys, env):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    if env:
        monkeypatch.setenv("OPENAI_API_KEY", env)
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import ModelChoice, load_choice, save_choice, stored_key

    save_choice(ModelChoice("openai", "gpt-5"), key="sk-saved")
    assert _chosen(monkeypatch, ["2", "-", "gpt-6.2-sol"]) == 0
    out = capsys.readouterr().out
    assert "or type - to remove it" in out
    assert "The key saved before is removed." in out
    assert "api_key" not in json.loads(models.model_path().read_text())
    assert stored_key(ModelChoice("openai", "")) == ""
    assert load_choice().model == "gpt-6.2-sol"
    if env:
        assert "OPENAI_API_KEY in the environment is used." in out
        assert "is not set" not in out
    else:
        assert "No key saved, and OPENAI_API_KEY is not set" in out


def test_a_key_in_the_environment_with_none_saved_is_said_used(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    assert _chosen(monkeypatch, ["2", "", ""]) == 0
    out = capsys.readouterr().out
    assert "✓ No key saved; OPENAI_API_KEY in the environment is used." in out
    assert "is not set" not in out


def test_a_compatible_server_moved_names_the_address_whose_key_is_removed(
        monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import ModelChoice, save_choice

    save_choice(ModelChoice("compatible", "llama3.1", "http://127.0.0.1:1/v1"),
                key="sk-old-server")
    assert _chosen(monkeypatch, ["3", "http://127.0.0.1:2/v1", "", "qwen"], listed=()) == 0
    out = capsys.readouterr().out
    assert ("The key saved before for http://127.0.0.1:1/v1 is removed: one choice and "
            "its key are saved at a time.") in out
    assert "Other (any OpenAI-compatible server) key" not in out
    assert "api_key" not in json.loads(models.model_path().read_text())


def test_another_provider_with_no_key_is_not_said_removed(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    from fastmdxplora.agent.models import ModelChoice, save_choice

    save_choice(ModelChoice("openai", "gpt-5"))
    assert _chosen(monkeypatch, ["1", "", "claude-sonnet-5-5", ""], listed=()) == 0
    assert "removed" not in capsys.readouterr().out


def test_a_saved_address_on_a_hosted_provider_keeps_its_key(monkeypatch, tmp_path, capsys):
    """A choice saved before the address was taken out for a provider with
    one of its own: its key is still the one saved for that provider."""
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    import fastmdxplora.agent.models as models

    models.model_path().write_text(json.dumps({
        "provider": "openai", "model": "gpt-5", "base_url": "http://127.0.0.1:9/v1",
        "api_key": "sk-saved"}), encoding="utf-8")
    assert _chosen(monkeypatch, ["2", "", ""]) == 0
    out = capsys.readouterr().out
    assert "The key saved before is used." in out
    assert "removed" not in out
    record = json.loads(models.model_path().read_text())
    assert record["api_key"] == "sk-saved" and "base_url" not in record


@pytest.mark.parametrize("env, saved, said", [
    ("sk-env", "", "Key read from: OPENAI_API_KEY in the environment"),
    ("", "sk-saved", "Key read from: the saved file"),
    ("", "", "Key read from: nowhere (OPENAI_API_KEY is not set and no key is saved)"),
])
def test_where_the_key_is_read_from_is_said_in_words(monkeypatch, tmp_path, env, saved, said):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    if env:
        monkeypatch.setenv("OPENAI_API_KEY", env)
    from fastmdxplora.agent.models import ModelChoice, describe_choice, save_choice

    save_choice(ModelChoice("openai", "gpt-6.2-sol"), key=saved)
    assert describe_choice().splitlines()[1] == said


@pytest.mark.parametrize("env", ["", "sk-env"])
def test_a_key_being_removed_is_not_sent_to_read_the_list(monkeypatch, tmp_path, capsys, env):
    """The list is read before the choice is saved; with no key typed it
    would be read with the saved one, the key being removed (it may have
    leaked)."""
    import io
    import urllib.request

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    if env:
        monkeypatch.setenv("OPENAI_API_KEY", env)
    from fastmdxplora.agent.models import ModelChoice, save_choice
    from fastmdxplora.cli.main import _choose_model

    save_choice(ModelChoice("openai", "gpt-5"), key="sk-being-removed")
    sent = []

    def provider(request, *args, **kwargs):
        sent.append(request.get_header("Authorization"))
        return io.BytesIO(json.dumps({"data": [{"id": "gpt-6.2-sol"}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", provider)
    answers = iter(["2", "-", "gpt-6.2-sol"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert _choose_model() == 0
    out = capsys.readouterr().out
    assert "Bearer sk-being-removed" not in sent
    if env:
        assert sent == ["Bearer sk-env"]
    else:
        assert sent == []
        assert "There is no key to read OpenAI's list" in out


def test_a_compatible_server_replaced_by_a_provider_names_its_address(
        monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    from fastmdxplora.agent.models import ModelChoice, save_choice

    save_choice(ModelChoice("compatible", "llama3.1", "http://127.0.0.1:1/v1"),
                key="sk-old-server")
    assert _chosen(monkeypatch, ["2", "", "gpt-6.2-sol"]) == 0
    out = capsys.readouterr().out
    removed = ("✓ The key saved before for http://127.0.0.1:1/v1 is removed: one choice "
               "and its key are saved at a time.")
    assert removed in out
    # What was done first, then what to do.
    assert out.index(removed) < out.index("No key saved, and OPENAI_API_KEY is not set")


def test_anthropic_offers_no_written_name_where_its_list_is_not_read(
        monkeypatch, tmp_path, capsys):
    """As for OpenAI: a name written in goes stale, so with no list read
    the name is typed, and the reason is said."""
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    prompts = []
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import load_choice
    from fastmdxplora.cli.main import _choose_model

    monkeypatch.setattr(models, "list_models", lambda choice, **kw: ())
    answers = iter(["1", "", "claude-sonnet-5-5", ""])

    def answer(prompt=""):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", answer)
    assert _choose_model() == 0
    out = capsys.readouterr().out
    assert "AI model: " in prompts
    assert not any(prompt.startswith("AI model [") for prompt in prompts)
    assert ("There is no key to read Anthropic's list of AI models with (none given, "
            "and ANTHROPIC_API_KEY not set), so type the AI model's name.") in out
    assert load_choice().model == "claude-sonnet-5-5"


def test_the_page_offers_no_written_anthropic_name_and_takes_none(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    from fastmdxplora.agent.models import load_choice
    from fastmdxplora.gui.agent_panel import model_endpoint

    anthropic = next(p for p in model_endpoint({})["providers"] if p["id"] == "anthropic")
    assert (anthropic["default_model"], anthropic["models"]) == ("", [])
    refused = model_endpoint({"provider": "anthropic", "model": ""})
    assert refused["ok"] is False
    assert refused["error"].startswith("There is no key to read Anthropic's list")
    assert load_choice() is None


def test_the_page_shows_no_written_anthropic_name_before_a_key(monkeypatch, tmp_path):
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from fastmdxplora.gui.server import start_dashboard_session
    from tests.test_the_workspace_says_its_studies import _study

    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path / "config"))
    study = _study(tmp_path / "ubiquitin", system="1UBQ")
    session = start_dashboard_session(output=str(study), host="127.0.0.1", port=0)
    note = "#agent-model-other-field .builder-card-note"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(60000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(session.url + "#overview", wait_until="domcontentloaded")
            page.wait_for_function("() => window.FastMDXAgent && "
                                   "document.querySelector('#agent-provider option')")
            page.evaluate("() => window.FastMDXAgent.openSettings()")
            page.select_option("#agent-provider", "openai")
            page.select_option("#agent-provider", "anthropic")
            shown = page.evaluate("""() => ({
                names: Array.from(document.querySelectorAll('#agent-model option'))
                    .map((o) => o.value).filter(Boolean),
                typed: document.getElementById('agent-model-other').value,
                field: !document.getElementById('agent-model-other-field').hidden})""")
            said = page.text_content(note)
            browser.close()
    finally:
        session.server.shutdown()
    assert errors == []
    assert "claude-sonnet-4-6" not in shown["names"]
    assert shown["typed"] == "" and shown["field"]
    assert said.startswith("No list read yet. Leave this empty and give the key")


def test_the_page_s_refusal_carries_no_backticks(monkeypatch, tmp_path):
    """The page shows its refusals as text: backticks would show as such."""
    monkeypatch.setenv("FASTMDXPLORA_CONFIG_DIR", str(tmp_path))
    import fastmdxplora.agent.models as models
    from fastmdxplora.agent.models import none_suggested
    from fastmdxplora.gui.agent_panel import model_endpoint

    monkeypatch.setattr(models, "list_models", lambda choice, **kw: ("o3", "gpt-4o"))
    refused = model_endpoint({"provider": "openai", "model": "", "api_key": "sk-x"})
    assert refused["error"] == ("OpenAI lists no gpt-N, gpt-N.M or gpt-N.M-sol AI model for "
                                "this key, so type the AI model's name.")
    # The command line keeps them, as code is marked there.
    assert "`gpt-N`" in none_suggested("openai", ("o3",), key_known=True)
