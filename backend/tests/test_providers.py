"""config/llm.yml keeps LiteLLM's model names; the harness gets its own provider."""

from __future__ import annotations

import pytest

from app.agents import providers
from app.config.llm_config import load_from_dict


@pytest.fixture
def configure(monkeypatch):
    def _configure(**llm):
        config = load_from_dict({"llm": llm, "embedding": {"model": "openai/e"}})
        monkeypatch.setattr(providers, "get_llm_config", lambda: config)
        providers.chat_model.cache_clear()

    yield _configure
    providers.chat_model.cache_clear()
    providers._open.clear()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("gpt-4o", ("openai", "gpt-4o")),
        ("openai/gpt-4o", ("openai", "gpt-4o")),
        ("ollama_chat/llama3.1", ("ollama", "llama3.1")),
        ("openrouter/meta/llama-3", ("openrouter", "meta/llama-3")),
    ],
)
def test_split_model(name, expected):
    assert providers.split_model(name) == expected


def test_azure(configure):
    configure(model="azure/dep", api_base="https://x.openai.azure.com", api_key="k",
              api_version="2024-08-01-preview")
    provider, model = providers.chat_model()
    assert model == "dep"
    assert (provider.name, provider.endpoint, provider.deployment, provider.api_version) == (
        "azure", "https://x.openai.azure.com", "dep", "2024-08-01-preview"
    )


def test_custom_endpoints_and_one_shared_provider(configure):
    configure(model="openai/local", api_base="http://llm:9000/v1", api_key="k")
    assert providers.chat_model()[0].base_url == "http://llm:9000/v1"
    assert providers.chat_model()[0] is providers.chat_model()[0]
    configure(model="ollama/llama3.1", api_base="http://ollama:11434")
    assert providers.chat_model()[0].base_url == "http://ollama:11434/v1"
