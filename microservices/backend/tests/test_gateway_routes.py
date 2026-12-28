"""The gateway only lets through what is listed, so everything has to be listed."""

from __future__ import annotations

import re

import pytest

from app.gateway import gateway_routes
from app.main import app

ROUTES = gateway_routes(app)


def _match(method: str, path: str) -> str | None:
    found = [r for r in ROUTES if method in r["methods"] and re.match(r["paths"][0][1:], path)]
    return max(found, key=lambda r: r["regex_priority"])["service"]["name"] if found else None


def test_every_endpoint_is_reachable():
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            assert _match(method.upper(), re.sub(r"\{.*?\}", "x1", path)), path
    names = [r["name"] for r in ROUTES]
    assert len(names) == len(set(names)) and len(names) > 50


@pytest.mark.parametrize(
    ("method", "path", "service"),
    [
        ("POST", "/api/auth/login", "sign-in"),
        ("POST", "/api/auth/refresh", "api"),
        ("POST", "/api/sessions/1/chat", "ai"),
        ("POST", "/api/agents/public/slug/chat", "ai"),
        ("POST", "/mcp", "ai"),
        ("POST", "/api/library", "uploads"),
        ("GET", "/api/library", "api"),
        ("POST", "/api/agents/1/knowledge", "uploads"),
        ("GET", "/api/agents/1/evals/runs/2", "api"),
        ("GET", "/api/admin/agents", None),
        ("GET", "/api/admin/nothing", None),
        ("GET", "/api/me/", None),
        ("PUT", "/api/me", None),
        ("GET", "/docs", None),
        ("GET", "/openapi.json", None),
    ],
)
def test_policies(method, path, service):
    assert _match(method, path) == service
