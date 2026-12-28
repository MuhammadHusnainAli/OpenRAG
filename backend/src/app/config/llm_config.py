"""Loader for ``config/llm.yml`` — the model/provider configuration.

Supports ``${VAR}`` and ``${VAR:-default}`` interpolation against the process
environment so secrets stay in ``.env`` and never in source. Chat models run through
agent-harness-adk (``app/agents/providers.py``), embeddings through LiteLLM; both get
api_base/api_key/api_version explicitly.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel

_ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)(?::-(.*?))?\}")
_LLM_YML = Path(__file__).with_name("llm.yml")


def interpolate(value: str) -> str:
    """Resolve ${VAR} / ${VAR:-default} against os.environ."""

    def repl(m: re.Match) -> str:
        var, default = m.group(1), m.group(2)
        return os.environ.get(var) or (default or "")

    return _ENV_RE.sub(repl, value)


def _resolve(node):
    if isinstance(node, str):
        return interpolate(node)
    if isinstance(node, dict):
        return {k: _resolve(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v) for v in node]
    return node


class ProviderConfig(BaseModel):
    model: str
    api_base: str | None = None
    api_key: str | None = None
    api_version: str | None = None
    deployment_name: str | None = None
    temperature: float = 0.0
    max_tokens: int | None = None
    dimensions: int | None = None

    def _clean(self, value: str | None) -> str | None:
        return value or None

    def litellm_kwargs(self) -> dict:
        """Per-call kwargs for litellm.aembedding."""
        out: dict = {}
        for key in ("api_base", "api_key", "api_version"):
            val = self._clean(getattr(self, key))
            if val:
                out[key] = val
        return out


class LLMSettings(BaseModel):
    llm: ProviderConfig
    embedding: ProviderConfig


def load_from_dict(data: dict) -> LLMSettings:
    resolved = _resolve(data)
    return LLMSettings(**resolved)


@lru_cache
def get_llm_config(path: str | None = None) -> LLMSettings:
    target = Path(path) if path else _LLM_YML
    with open(target, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return load_from_dict(data)
