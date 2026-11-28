"""In-process fake of the Microsoft identity platform and Graph, for offline tests.

Installed by ``conftest.py`` over ``requests.Session.request`` and the module
``request`` the auth code calls. Responses come from the live-captured mocks;
``queue()`` lets a test force one response (401, 403, 404, 429 with
Retry-After) for the next call. Every call is recorded in ``calls``.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from mocks import load_error_fixture, load_mock

TENANT = "00000000-0000-0000-0000-000000000000"
GOOD_SECRET = "fake-secret-value"
GRAPH = "https://graph.microsoft.com"


class FakeResponse:
    def __init__(self, status: int, body=None, headers=None, text: str | None = None):
        self.status_code = status
        self.headers = headers or {}
        if text is not None:
            self.text = text
        elif body is None:
            self.text = ""
        else:
            self.text = json.dumps(body)
        self.content = self.text.encode()
        self.reason = {200: "OK", 201: "Created", 204: "No Content", 400: "Bad Request",
                       401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
                       429: "Too Many Requests"}.get(status, "Status")
        self.url = ""

    def json(self):
        return json.loads(self.text)


class FakeGraph:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.token_calls = 0
        self._queued: list[FakeResponse] = []

    def reset(self) -> None:
        self.calls.clear()
        self.token_calls = 0
        self._queued.clear()

    def queue(self, response: FakeResponse) -> None:
        self._queued.append(response)

    def queue_error(self, key: str, status: int, headers: dict | None = None) -> None:
        self.queue(FakeResponse(status, load_error_fixture(key), headers))

    # -- identity platform ---------------------------------------------------
    def token_request(self, method, url, data=None, **_kw):
        self.token_calls += 1
        if data and data.get("client_secret") != GOOD_SECRET:
            return FakeResponse(401, {"error": "invalid_client",
                                      "error_description": "AADSTS7000215: Invalid client secret provided."})
        return FakeResponse(200, {"access_token": "tok-{0}".format(self.token_calls), "expires_in": 3600,
                                  "token_type": "Bearer"})

    # -- Graph ---------------------------------------------------------------
    def request(self, method, url, params=None, json=None, headers=None, **_kw):
        self.calls.append({"method": method, "url": url, "params": params, "json": json,
                           "headers": dict(headers or {})})
        if self._queued:
            return self._queued.pop(0)
        return self._route(method, url, params or {}, json)

    def _route(self, method, url, params, body):
        parsed = urlparse(url)
        path = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        query.update({k: str(v) for k, v in params.items()})
        if not url.startswith(GRAPH + "/"):
            return FakeResponse(404, load_error_fixture("graph-404-not-found"))
        if "$skiptoken" in query and path.endswith("/users"):
            return self._page(load_mock("list_users"), query, "users")
        if path.endswith("/0000000000") or path.endswith("/00000000-0000-0000-0000-000000000000"):
            return FakeResponse(404, load_error_fixture("graph-404-not-found"))
        if "notAProperty" in str(query.get("$filter", "")):
            return FakeResponse(400, load_error_fixture("graph-400-bad-filter"))
        if path == "/v1.0/security/secureScores":
            return FakeResponse(403, load_error_fixture("graph-403-forbidden"))
        if path == "/v1.0/users" and method == "GET":
            return self._page(load_mock("list_users"), query, "users")
        if path.startswith("/v1.0/users/") and path.endswith("/revokeSignInSessions") and method == "POST":
            return FakeResponse(200, load_mock("revoke_user_sessions"))
        if path.startswith("/v1.0/users/") and method == "GET":
            return FakeResponse(200, load_mock("get_user"))
        if path.startswith("/v1.0/users/") and method == "PATCH":
            return FakeResponse(204, text="")
        if path == "/v1.0/auditLogs/signIns" and method == "GET":
            return FakeResponse(200, load_mock("list_user_sign_ins"))
        if path == "/v1.0/auditLogs/directoryAudits" and method == "GET":
            return self._page(load_mock("list_directory_audits"), query, "directoryAudits")
        if path == "/v1.0/identityProtection/riskyUsers" and method == "GET":
            return self._page(load_mock("get_risky_users_list"), query, "riskyUsers")
        if path.startswith("/v1.0/identityProtection/riskyUsers/") and path.endswith(
                ("/confirmCompromised", "/confirmSafe", "/dismiss")) and method == "POST":
            return FakeResponse(204, text="")
        if path.startswith("/v1.0/identityProtection/riskyUsers/") and method == "GET":
            return FakeResponse(200, load_mock("get_risky_user_details"))
        if path == "/v1.0/identityProtection/riskDetections" and method == "GET":
            return self._page(load_mock("list_risk_detections"), query, "riskDetections")
        if path == "/v1.0/groups" and method == "GET":
            return self._page(load_mock("get_groups"), query, "groups")
        if path.startswith("/v1.0/groups/") and path.endswith("/members") and method == "GET":
            return FakeResponse(200, load_mock("get_group_users"))
        if path == "/v1.0/identity/conditionalAccess/namedLocations" and method == "GET":
            return FakeResponse(200, load_mock("get_all_named_locations"))
        if path == "/v1.0/identity/conditionalAccess/namedLocations" and method == "POST":
            return FakeResponse(201, load_mock("create_ip_range_location"))
        if path.startswith("/v1.0/identity/conditionalAccess/namedLocations/") and method == "GET":
            return FakeResponse(200, load_mock("create_ip_range_location"))
        if path.startswith("/v1.0/identity/conditionalAccess/namedLocations/") and method == "PATCH":
            return FakeResponse(200, load_mock("block_new_ips"))
        if path == "/v1.0/identity/conditionalAccess/policies" and method == "GET":
            return FakeResponse(200, load_mock("list_conditional_access_policies"))
        if path.startswith("/v1.0/identity/conditionalAccess/policies/") and method == "GET":
            return FakeResponse(200, load_mock("get_conditional_access_policy"))
        if path.startswith("/beta/") and method in ("PATCH", "POST", "PUT"):
            return FakeResponse(200, load_mock("execute_api_request"))
        return FakeResponse(404, load_error_fixture("graph-404-not-found"))

    def _page(self, mock: dict, query: dict, kind: str) -> FakeResponse:
        """Serve the captured page; with a skiptoken, serve the second page; the first page links to it."""
        items = list(mock.get("value", []))
        if "$skiptoken" in query:
            return FakeResponse(200, {"@odata.context": mock.get("@odata.context"),
                                      "value": items[-1:]})
        page = {"@odata.context": mock.get("@odata.context"), "value": items[:1]}
        page["@odata.nextLink"] = "{0}/v1.0/{1}?$skiptoken=page2".format(GRAPH, kind)
        return FakeResponse(200, page)


STATE = FakeGraph()
