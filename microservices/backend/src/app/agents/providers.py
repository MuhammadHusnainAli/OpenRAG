"""The chat model as an agent-harness provider.

``config/llm.yml`` keeps naming models the LiteLLM way (``azure/my-deployment``), which
embeddings still use. The harness speaks to each vendor directly, so the prefix is
mapped to its provider here.
"""

from __future__ import annotations

from functools import lru_cache

from agent_harness import Provider, get_provider

from app.config import get_llm_config

# LiteLLM prefix -> harness provider, where the names differ
_NAMES = {
    "ollama_chat": "ollama",
    "together_ai": "together",
    "fireworks_ai": "fireworks",
    "lm_studio": "lmstudio",
    "hosted_vllm": "vllm",
    "azure_ai": "azure-foundry",
    "vertex_ai": "vertex",
}
_OPENAI_FORMAT = {"ollama", "lmstudio", "vllm"}     # served under /v1
_TIMEOUT_S = 120
_open: list[Provider] = []


def split_model(name: str) -> tuple[str, str]:
    """'groq/llama-3.3' -> ('groq', 'llama-3.3'); a bare name is OpenAI's."""
    prefix, _, model = name.partition("/")
    if not model:
        return "openai", prefix
    prefix = prefix.lower()
    return _NAMES.get(prefix, prefix), model


@lru_cache(maxsize=32)
def chat_model(name: str | None = None) -> tuple[Provider, str]:
    """(provider, model id). Cached: a provider owns its connection pool and its
    circuit breaker, which only work when requests share them."""
    cfg = get_llm_config().llm
    vendor, model = split_model(name or cfg.model)
    kwargs: dict = {"timeout": _TIMEOUT_S, "max_retries": 2}
    if cfg.api_key:
        kwargs["api_key"] = cfg.api_key
    if vendor in ("azure", "azure-foundry"):
        kwargs["deployment"] = model
        if cfg.api_base:
            kwargs["endpoint"] = cfg.api_base
        if cfg.api_version:
            kwargs["api_version"] = cfg.api_version
    elif cfg.api_base:
        base = cfg.api_base.rstrip("/")
        if vendor in _OPENAI_FORMAT and not base.endswith("/v1"):
            base += "/v1"
        kwargs["base_url"] = base
    provider = get_provider(vendor, cached=False, **kwargs)
    _open.append(provider)
    return provider, model


async def close_providers() -> None:
    """Called once, on shutdown."""
    while _open:
        await _open.pop().aclose()
