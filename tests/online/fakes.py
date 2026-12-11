"""A fake HTTP layer for googleapiclient: routes requests by URL path, records them.

The real API clients are built from Google's own bundled API definitions (discovery
documents), so these tests check that every request we send is one the real API accepts
(method names, required parameters, URL paths), without network access.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import httplib2
from googleapiclient.discovery import build


class RoutingHttp:
    def __init__(self, routes):
        # routes: list of (method, path_suffix, handler(query) -> (status, body))
        self.routes = routes
        self.calls = []

    def request(self, uri, method="GET", body=None, headers=None, redirections=None, connection_type=None):
        parsed = urlparse(uri)
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        self.calls.append({"method": method, "path": parsed.path, "query": query, "uri": uri})
        for route_method, suffix, handler in self.routes:
            if method == route_method and parsed.path.endswith(suffix):
                status, payload = handler(query)
                content = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
                return httplib2.Response({"status": status}), content
        return httplib2.Response({"status": 404}), json.dumps(
            {"error": {"code": 404, "message": f"no fake route for {method} {parsed.path}"}}).encode()

    def calls_to(self, suffix):
        return [c for c in self.calls if c["path"].endswith(suffix)]


def services(http):
    youtube = build("youtube", "v3", http=http, static_discovery=True, cache_discovery=False)
    analytics = build("youtubeAnalytics", "v2", http=http, static_discovery=True, cache_discovery=False)
    return youtube, analytics


def error(status, reason, message="error"):
    return status, {"error": {"code": status, "message": message, "errors": [{"reason": reason, "message": message}]}}
