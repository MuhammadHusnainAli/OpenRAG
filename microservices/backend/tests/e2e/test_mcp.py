"""The MCP server, spoken to by a real MCP client over HTTP."""

from __future__ import annotations

import httpx
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from app.main import app
from app.mcp_server import mcp_app
from tests._support import ingest, upload_file

pytestmark = pytest.mark.e2e


def _client(key: str) -> Client:
    def factory(headers=None, timeout=None, auth=None, **_kw):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), headers=headers, timeout=timeout, auth=auth
        )

    return Client(
        StreamableHttpTransport(
            "http://localhost/mcp",
            headers={"Authorization": f"Bearer {key}"},
            httpx_client_factory=factory,
        )
    )


async def _key(c) -> str:
    return (await c.post("/api/me/api-keys", json={"name": "mcp"})).json()["key"]


async def test_tools_answer_for_the_owner_of_the_key(make_user):
    c, _ = await make_user()
    stranger, _ = await make_user()
    doc = (await c.post("/api/library", files=upload_file())).json()
    await ingest(doc["id"])

    # opened here, not in a fixture: it has to be closed by the task that opened it
    async with mcp_app.lifespan(app), _client(await _key(c)) as mcp:
        names = {t.name for t in await mcp.list_tools()}
        assert names == {"search_library", "count_documents", "list_documents", "read_document"}
        hits = (await mcp.call_tool("search_library", {"query": "capital"})).structured_content
        assert "Paris" in hits["result"][0]["text"]
        count = (await mcp.call_tool("count_documents", {"file_type": "txt"})).structured_content
        assert count["total"]["documents"] == 1
        listed = (await mcp.call_tool("list_documents", {})).structured_content
        assert listed["documents"][0]["id"] == doc["id"]
        read = await mcp.call_tool("read_document", {"document_id": doc["id"]})
        assert len(read.structured_content["passages"]) == 1

        async with _client(await _key(stranger)) as other:
            read = await other.call_tool("read_document", {"document_id": doc["id"]})
            assert read.structured_content["passages"] == []
            count = (await other.call_tool("count_documents", {})).structured_content
            assert count["total"]["documents"] == 0


async def test_a_key_is_required(client):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    for headers in ({}, {"Authorization": "Bearer orag_wrong"}, {"Authorization": "Bearer x"}):
        r = await client.post("http://localhost/mcp", json=body, headers=headers)
        assert r.status_code == 401
