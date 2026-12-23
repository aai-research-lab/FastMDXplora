"""No test reads a person's AI key or asks a hosted provider.

Saving an AI model choice, or opening Settings, asks the provider for its
list. Tests that only meant to save a choice sent their stand-in key to
Anthropic, and on a computer with ANTHROPIC_API_KEY set they sent that
key. `conftest.py` unsets each provider's key variable and refuses a
request to a hosted provider's address; these tests hold it to that.
"""

from __future__ import annotations

import os
import urllib.error
import urllib.request

import pytest

from fastmdxplora.agent.models import PROVIDERS


@pytest.mark.parametrize("provider", sorted(PROVIDERS))
def test_no_provider_s_key_is_read_from_the_environment(provider):
    assert PROVIDERS[provider]["env"] not in os.environ


@pytest.mark.parametrize("url", [
    "https://api.anthropic.com/v1/models",
    "https://api.openai.com/v1/models",
    "https://api.openai.com/v1/chat/completions",
    "https://api.deepseek.com/models",
    "https://openrouter.ai/api/v1/models",
])
def test_a_hosted_provider_is_not_asked(url):
    with pytest.raises(urllib.error.URLError, match="which no test asks"):
        urllib.request.urlopen(urllib.request.Request(url), timeout=5)


def test_saving_a_choice_with_a_key_connects_to_no_one(monkeypatch):
    import socket

    from fastmdxplora.gui.agent_panel import model_endpoint

    reached = []
    real = socket.socket.connect

    def connect(self, address, *args, **kwargs):
        reached.append(address)
        return real(self, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    answer = model_endpoint({"provider": "anthropic", "model": "claude-sonnet-4-6",
                             "api_key": "sk-not-real"})
    assert answer["ok"]
    assert answer["models"] == list(PROVIDERS["anthropic"]["models"])
    assert reached == []
