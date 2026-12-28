"""Shared fixtures for the service-backed suites (integration + e2e).

Both suites run against REAL Postgres + Qdrant + RabbitMQ (provided by the
`test` profile in docker-compose.yml) but mock the two things that need paid
API keys / network: the embedding models and the LLM agent stream. That keeps
the tests deterministic and offline while still exercising the full
request → service → repository → DB / vector-store path.

`tests/integration/conftest.py` and `tests/e2e/conftest.py` re-export the names
they need from here so the same fixtures back both suites.
"""

from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from admin_api.main import app as admin_app
from httpx import ASGITransport, AsyncClient
from qdrant_client import models
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_llm_config
from app.main import app
from app.rag.qdrant import ensure_collection
from app.services import ingestion

PASSWORD = "averylongpassword1"
BASE_URL = "http://test"

# The database owner, whom row-level security doesn't apply to. The app itself never
# connects like this; tests use it to reset data and to look behind the scenes.
owner_engine = create_async_engine(
    os.environ.get("OWNER_DATABASE_URL", os.environ["DATABASE_URL"]), poolclass=NullPool
)


async def as_owner(sql: str, **params) -> list:
    async with owner_engine.begin() as db:
        result = await db.execute(text(sql), params)
        return list(result.all()) if result.returns_rows else []


async def ingest(document_id: str, *, can_retry: bool = False) -> None:
    """What the worker does with a chat or library document."""
    [(tenant,)] = await as_owner("SELECT tenant_id FROM documents WHERE id = :i", i=document_id)
    await ingestion._process(
        ingestion._DOCUMENT, document_id, str(tenant), can_retry=can_retry
    )


async def ingest_agent(document_id: str) -> None:
    [(tenant,)] = await as_owner(
        "SELECT tenant_id FROM agent_documents WHERE id = :i", i=document_id
    )
    await ingestion._process(ingestion._AGENT, document_id, str(tenant), can_retry=False)


async def _gateway(scope, receive, send) -> None:
    """Sends each path to the service that has it, like Kong (infra/kong)."""
    target = admin_app if scope["path"].startswith("/api/admin/") else app
    await target(scope, receive, send)


def _new_transport() -> ASGITransport:
    return ASGITransport(app=_gateway)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _prepare_collection():
    await ensure_collection()
    yield


@pytest_asyncio.fixture(autouse=True)
async def _clean_db():
    """Truncate user-owned data + ephemeral tables between tests (FK CASCADE
    clears agents/conversations/documents/messages/tokens)."""
    await as_owner("TRUNCATE tenants, login_attempts, rate_limit_counters CASCADE")
    yield


@pytest.fixture(autouse=True)
def _mock_models(monkeypatch):
    """Replace embeddings + the LLM agent stream with deterministic offline stand-ins."""
    dim = get_llm_config().embedding.dimensions or 3072

    async def fake_dense(texts: list[str]):
        return [[0.01] * dim for _ in texts]

    async def fake_dense_query(_text: str):
        return [0.01] * dim

    def fake_sparse(texts: list[str]):
        return [models.SparseVector(indices=[1, 2, 3], values=[1.0, 1.0, 1.0]) for _ in texts]

    # patch at the call sites (index.py / search.py import the names directly)
    monkeypatch.setattr("app.rag.index.embed_dense", fake_dense)
    monkeypatch.setattr("app.rag.index.embed_sparse", fake_sparse)
    monkeypatch.setattr("app.rag.search.embed_dense_query", fake_dense_query)
    monkeypatch.setattr("app.rag.search.embed_sparse", fake_sparse)

    async def fake_stream(**_kwargs):
        yield {"type": "token", "data": "Test answer."}
        usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
        yield {"type": "answer", "citations": [], "usage": usage}
        yield {"type": "done", "citations": [], "grounding": None, "usage": usage}

    monkeypatch.setattr("app.services.chat_service.stream_agent", fake_stream)
    monkeypatch.setattr("app.services.agent_chat_service.stream_agent", fake_stream)


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=_new_transport(), base_url=BASE_URL) as c:
        yield c


@pytest_asyncio.fixture
async def make_user():
    """Factory → a fresh authenticated AsyncClient + its email (cookies stick).

    Everyone starts a company of their own; ``colleague_of`` joins that client's."""
    clients: list[AsyncClient] = []

    async def _make(colleague_of: AsyncClient | None = None) -> tuple[AsyncClient, str]:
        await as_owner("DELETE FROM rate_limit_counters")   # all from one address
        c = AsyncClient(transport=_new_transport(), base_url=BASE_URL)
        clients.append(c)
        email = f"u{uuid.uuid4().hex[:10]}@example.com"
        body = {"email": email, "password": PASSWORD, "display_name": "User"}
        if colleague_of is not None:
            r = await colleague_of.post("/api/admin/invites", json={"email": email})
            body["invite_token"] = r.json()["link"].split("invite=")[1]
        for path in ("register", "login"):
            r = await c.post(f"/api/auth/{path}", json=body)
            assert r.is_success, r.text
        return c, email

    yield _make
    for c in clients:
        await c.aclose()


async def set_tokens_used(email: str, tokens: int, ago: str = "0 minutes") -> None:
    await as_owner(
        "INSERT INTO token_usage (user_id, tenant_id, bucket, tokens) "
        "SELECT id, tenant_id, date_bin('5 minutes', now() - CAST(:a AS text)::interval, 'epoch'), "
        ":t FROM users WHERE email = :e "
        "ON CONFLICT (user_id, bucket) DO UPDATE SET tokens = :t",
        t=tokens, e=email, a=ago,
    )


def upload_file(name: str = "doc.txt", body: bytes = b"The capital of France is Paris."):
    return {"file": (name, body, "text/plain")}
