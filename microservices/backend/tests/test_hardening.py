"""Unit coverage for the security-relevant helpers."""

from __future__ import annotations

import pytest
from docx import Document
from pydantic import ValidationError
from starlette.requests import Request

from app.config.settings import Settings
from app.core import rate_limit
from app.rag.parsing import ParseError, parse_document
from app.services import oauth_service
from app.utils.files import _display_name


def _settings(**kw):
    return Settings(_env_file=None, database_url="postgresql+asyncpg://x/y", **kw)


def test_production_rejects_weak_secret():
    with pytest.raises(ValidationError):
        _settings(app_env="production", secret_key="short")
    _settings(app_env="development", secret_key="short")


def test_blank_optionals_become_none():
    s = _settings(secret_key="x" * 32, qdrant_api_key="", smtp_host="")
    assert s.qdrant_api_key is None and s.smtp_host is None


@pytest.mark.parametrize(
    ("hops", "expected"), [(0, "9.9.9.9"), (1, "2.2.2.2"), (2, "1.1.1.1")]
)
def test_client_ip_only_trusts_our_proxies(monkeypatch, hops, expected):
    monkeypatch.setattr(rate_limit._settings, "trusted_proxy_count", hops)
    scope = {
        "type": "http",
        "headers": [(b"x-forwarded-for", b"6.6.6.6, 1.1.1.1, 2.2.2.2")],
        "client": ("9.9.9.9", 1),
    }
    assert rate_limit.client_ip(Request(scope)) == expected


@pytest.mark.parametrize(
    ("method", "path", "bucket"),
    [
        ("POST", "/api/auth/login", "auth"),
        ("POST", "/api/auth/refresh", "session"),
        ("POST", "/api/me/password", "auth"),
        ("POST", "/api/agents/public/abc/chat", "chat"),
        ("POST", "/api/agents/1/knowledge", "upload"),
        ("POST", "/api/sessions/1/documents/2/reindex", "upload"),
        ("POST", "/api/sessions/1/search", "search"),
        ("GET", "/api/sessions/1/documents", None),
        ("POST", "/api/library", "library"),
        ("POST", "/api/library/1/reindex", "library"),
        ("POST", "/api/library/search", "search"),
        ("POST", "/mcp", "mcp"),
    ],
)
def test_rate_limit_buckets(method, path, bucket):
    match = rate_limit.spec_for(method, path)
    assert (match[0] if match else None) == bucket


@pytest.mark.parametrize(
    ("tenant", "claims", "ok"),
    [
        ("common", {}, False),
        ("common", {"xms_edov": True}, True),
        ("common", {"xms_edov": "0"}, False),
        ("my-tenant-id", {}, True),
    ],
)
def test_microsoft_email_trust(monkeypatch, tenant, claims, ok):
    monkeypatch.setattr(oauth_service._settings, "microsoft_tenant", tenant)
    assert oauth_service._microsoft_email_verified(claims) is ok


def test_docx_tables_are_extracted_in_order(tmp_path):
    doc = Document()
    doc.add_paragraph("before")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "price", "42"
    doc.add_paragraph("after")
    path = tmp_path / "t.docx"
    doc.save(path)
    blocks = parse_document(str(path))
    assert [b.kind for b in blocks] == ["text", "table", "text"]
    assert "| price | 42 |" in blocks[1].text


def test_corrupt_pdf_is_a_parse_error(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"%PDF-1.7 garbage")
    with pytest.raises(ParseError):
        parse_document(str(path))


def test_display_name():
    assert _display_name("..\\..\\a\nb.txt", ".txt") == "ab.txt"
    assert _display_name(".txt", ".txt").endswith(".txt")
