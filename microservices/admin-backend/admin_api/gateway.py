"""Writes the gateway's routes from the APIs themselves.

    python -m admin_api.gateway /gateway/routes.yml

Runs on every `docker compose up`, so an endpoint that was added to the code is reachable
through Kong after the next start, and one that was removed no longer is. Everything else
under /api is refused by the gateway. What may be done with a route (how often, how large,
from where) is decided by the Kong service it belongs to, see infra/kong/kong.yml.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict

from fastapi import FastAPI

from app.core.rate_limit import spec_for

# the kinds of request that core/rate_limit.py tells apart -> service in kong.yml
_SERVICES = {
    "auth": "sign-in",
    "chat": "ai",
    "search": "ai",
    "mcp": "ai",
    "upload": "uploads",
    "library": "uploads",
}
_ADMIN = "/api/admin/"


def service_for(method: str, path: str) -> str:
    if path.startswith(_ADMIN):
        return "admin-api"
    kind = spec_for(method, path)
    return _SERVICES.get(kind[0], "api") if kind else "api"


def _pattern(path: str) -> str:
    return "~" + re.sub(r"\{\w+\}", "[^/]+", path) + "$"


def _endpoints(app: FastAPI) -> list[tuple[str, set[str]]]:
    """As the API describes itself. /docs and /openapi.json aren't in there, so they stay
    off the public address."""
    return [
        (path, {method.upper() for method in operations})
        for path, operations in app.openapi()["paths"].items()
    ]


def gateway_routes(main_app: FastAPI, admin_app: FastAPI) -> list[dict]:
    # the admin service also answers sign-in and health; those go to the main API
    endpoints = [("/mcp", {"GET", "POST", "DELETE"}), *_endpoints(main_app)] + [
        (path, methods) for path, methods in _endpoints(admin_app) if path.startswith(_ADMIN)
    ]
    grouped: dict[tuple[str, str], set[str]] = defaultdict(set)
    for path, methods in endpoints:
        for method in methods:
            grouped[path, service_for(method, path)].add(method)
    return [
        {
            "name": f"{service}{re.sub(r'[^a-z0-9_]+', '-', path)}".rstrip("-"),
            "service": {"name": service},
            "paths": [_pattern(path)],
            "methods": sorted(methods | {"OPTIONS"}),
            # a fixed path before one with a placeholder in the same position
            "regex_priority": sum(1 for part in path.split("/") if part and "{" not in part),
            "protocols": ["http", "https"],
            "strip_path": False,
            "preserve_host": True,
            "request_buffering": False,
            "response_buffering": False,        # answers are streamed word by word
        }
        for (path, service), methods in sorted(grouped.items())
    ]


def main(target: str) -> None:
    from admin_api.main import app as admin_app
    from app.main import app as main_app

    routes = gateway_routes(main_app, admin_app)
    with open(target, "w", encoding="utf-8") as file:       # JSON is YAML too
        json.dump({"_format_version": "3.0", "routes": routes}, file, indent=1)
    print(f"{len(routes)} routes for the gateway")


if __name__ == "__main__":
    main(sys.argv[1])
