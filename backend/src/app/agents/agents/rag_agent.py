"""The agentic RAG loop, built with LangChain's ``create_agent``.

One loop serves conversations and custom agents; they differ only in the scope the
tools are bound to, the role prompt and the model. An agent is constructed per
request so that binding can't leak between callers.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from functools import lru_cache

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain_core.messages import AIMessage
from langchain_litellm import ChatLiteLLM

from app.agents.prompts import build_system_prompt
from app.agents.sources import SourceRegistry, strip_markers
from app.agents.tools import DocumentInfo, make_document_tools
from app.config import get_llm_config, get_settings
from app.rag.search import Scope

_settings = get_settings()


@lru_cache(maxsize=32)
def _model(name: str | None = None) -> ChatLiteLLM:
    """Chat model from config/llm.yml; ``name`` overrides only the model string."""
    cfg = get_llm_config().llm
    cfg.apply_chat_env()  # export provider env vars LiteLLM expects
    return ChatLiteLLM(
        model=name or cfg.model,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
        max_retries=2,
        request_timeout=120,
        model_kwargs=cfg.litellm_kwargs(),  # api_base/api_key/api_version passthrough
    )


def _content_to_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    return ""


async def stream_agent(
    *,
    scope: Scope,
    load_documents: Callable[[], Awaitable[list[DocumentInfo]]],
    history: list[dict],
    user_message: str,
    instructions: str | None = None,
    model: str | None = None,
) -> AsyncGenerator[dict, None]:
    """Yields ``token`` and ``step`` events, then a terminal ``done`` event."""
    sources = SourceRegistry()
    limit = _settings.max_tool_iterations
    agent = create_agent(
        _model(model),
        tools=make_document_tools(scope=scope, sources=sources, load_documents=load_documents),
        system_prompt=build_system_prompt(instructions),
        # past the limit the model is told to answer with what it has
        middleware=[ToolCallLimitMiddleware(run_limit=limit, exit_behavior="continue")],
    )
    messages = [
        {**m, "content": strip_markers(m["content"])} if m["role"] == "assistant" else m
        for m in history
    ]
    messages.append({"role": "user", "content": user_message})

    usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    answer, message_id = "", None
    async for mode, data in agent.astream(
        {"messages": messages},
        stream_mode=["messages", "custom"],
        config={"recursion_limit": 6 * limit + 10},
    ):
        if mode == "custom":
            yield data
            continue
        chunk = data[0]
        if not isinstance(chunk, AIMessage):  # chunks, or whole replies if not streamed
            continue
        if text := _content_to_text(chunk.content):
            if answer and chunk.id != message_id:
                text = "\n\n" + text  # the model spoke before a tool call: keep them apart
            message_id = chunk.id
            answer += text
            yield {"type": "token", "data": text}
        if um := chunk.usage_metadata:
            for key in usage:
                usage[key] += um.get(key, 0) or 0
    yield {"type": "done", "citations": sources.cited_in(answer), "usage": usage}
