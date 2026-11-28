"""Live-capture Entra ID fixtures for microsoft-entra-id-v2 (1.0.0).

Runs the connector's real operation code (loaded by path through
``tools/sdk_stubs.py``) against the tenant, one call per operation plus the
error cases, and writes:

- raw captures to ``scratch/captures/`` (gitignored, never committed), and
- sanitised fixtures to ``mocks/microsoft_entra_id/<op>.json`` and
  ``mocks/errors/<name>.json``, after ``sanitize()`` has removed tenant ids,
  client ids, user principal names, IPv4 addresses and host names.

Writes touch only scratch targets. The two scratch users are chosen by first
name prefix from ``ENTRA_SCRATCH_PREFIX_A`` and ``ENTRA_SCRATCH_PREFIX_B``.
The capture refuses any prefix that matches a protected account. Every change
is restored in a ``finally`` block where a restore exists. The probe named
location is deleted at the end.

Usage (repo root, credentials injected by envrun, never printed)::

    envrun <path>/.env.m365 -- env ENTRA_SCRATCH_PREFIX_A=<first name> \\
        ENTRA_SCRATCH_PREFIX_B=<first name> .venv/bin/python tools/capture_entra_id.py

Env: ``M365_TENANT_ID``, ``M365_CLIENT_ID``, ``M365_CLIENT_SECRET``, and
``M365_TEST_USER_UPN`` (its domain is sanitised too).
"""
from __future__ import annotations

import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import sdk_stubs  # noqa: E402

SCRATCH = REPO / "scratch" / "captures"
MOCKS = REPO / "mocks"
OP_MOCKS = MOCKS / "microsoft_entra_id"
ERR_MOCKS = MOCKS / "errors"

AUTH_APP = "Without a User - Application Permission"
PROTECTED_PREFIXES = tuple(p for p in os.environ.get("ENTRA_PROTECTED_PREFIXES", "").lower().split(",") if p)
PLACEHOLDER_IP = "192.0.2.10"
PLACEHOLDER_HOST = "host01.contoso.example"
PLACEHOLDER_USER = "user@contoso.example"
PLACEHOLDER_GUID = "00000000-0000-0000-0000-000000000000"
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_UPN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_ONMS = re.compile(r"[A-Za-z0-9-]+\.onmicrosoft\.com", re.IGNORECASE)
_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}T")
_PROBE_NAME = re.compile(r"fsr-probe-[0-9a-f]+")
_HOST_KEYS = {"computerDnsName", "deviceName", "hostName"}
#: Person-identifying fields. Object ids are kept (they tie a mock together); names and contact data are not.
_NAME_KEYS = {"displayName", "userDisplayName", "givenName", "surname", "jobTitle", "department",
              "officeLocation", "mobilePhone", "businessPhones", "streetAddress", "city", "postalCode",
              "state", "country", "mailNickname"}
_ADDRESS_KEYS = {"mail", "userPrincipalName", "otherMails", "proxyAddresses", "upn"}


def _env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit("missing env var " + name)
    return value


def config(secret: str | None = None) -> dict[str, Any]:
    return {
        "auth_type": AUTH_APP,
        "resource": "https://graph.microsoft.com",
        "tenant_id": _env("M365_TENANT_ID"),
        "client_id": _env("M365_CLIENT_ID"),
        "client_secret": secret if secret is not None else _env("M365_CLIENT_SECRET"),
        "verify_ssl": True,
        "config_id": "capture",
    }


def sensitive_literals() -> list[str]:
    """Strings that must never reach a tracked file."""
    out = [os.environ.get("M365_TENANT_ID", ""), os.environ.get("M365_CLIENT_ID", "")]
    upn = os.environ.get("M365_TEST_USER_UPN", "")
    if "@" in upn:
        out.append(upn.split("@", 1)[1])
    out.append(upn)
    return [s for s in out if s and len(s) > 3]


def sanitize(value: Any) -> Any:
    """Recursively replace identity-bearing strings with placeholders and normalise timestamps."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in _HOST_KEYS and isinstance(v, str):
                out[k] = PLACEHOLDER_HOST
            elif k in _NAME_KEYS and isinstance(v, str):
                out[k] = "Sample value"
            elif k in _NAME_KEYS and v not in (None, "", [], {}):
                out[k] = ["Sample value"] if isinstance(v, list) else "Sample value"
            elif k in _ADDRESS_KEYS and isinstance(v, str):
                out[k] = PLACEHOLDER_USER
            elif k in _ADDRESS_KEYS and isinstance(v, list) and v:
                out[k] = [PLACEHOLDER_USER]
            else:
                out[k] = sanitize(v)
        return out
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, str):
        text = value
        for literal in sensitive_literals():
            if literal in text:
                text = text.replace(literal, PLACEHOLDER_GUID if literal.count("-") == 4 else "contoso.example")
        text = _UPN.sub(PLACEHOLDER_USER, text)
        text = _ONMS.sub("contoso.example", text)
        text = _IPV4.sub(PLACEHOLDER_IP, text)
        text = _PROBE_NAME.sub("sample-object", text)
        text = _TIMESTAMP.sub("2026-01-15T", text)
        return text
    return value


def assert_clean(payload: str) -> None:
    for literal in sensitive_literals():
        if literal in payload:
            raise SystemExit("sanitiser left a sensitive literal behind; refusing to write")


def write_json(path: Path, value: Any, tracked: bool = True) -> None:
    """Write JSON. Tracked (mocks/) files must be clean; scratch captures are local and may hold identifiers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    if tracked:
        assert_clean(text)
    path.write_text(text)


def error_envelope(message: str) -> dict[str, Any]:
    """Turn the connector's error string into the Graph error body it came from."""
    code = re.search(r"Code=([^|]+)", message)
    text = re.search(r"Message=(.*)$", message, re.S)
    if code and text:
        body = {"error": {"code": code.group(1).strip(), "message": text.group(1).strip()}}
    else:
        body = {"error": {"code": "AuthenticationFailed", "message": message}}
    return body


def _scratch_user(ops, ci, prefix: str) -> dict[str, Any]:
    """Find a scratch user by first-name prefix. Refuses protected accounts."""
    if not prefix or prefix.lower().startswith(PROTECTED_PREFIXES):
        raise SystemExit("scratch prefix is missing or protected")
    found = ops.list_users(config(), {
        "filter": "startswith(userPrincipalName,'{0}')".format(prefix),
        "select": "id,displayName,userPrincipalName,accountEnabled", "top": 1}, ci)
    rows = found.get("value", [])
    if not rows:
        raise SystemExit("no scratch user matches the configured prefix")
    return rows[0]


def run_reads(ops, ci, results: dict[str, Any], alicia: dict[str, Any]) -> dict[str, Any]:
    """Read-only captures. Returns the ids the later steps need."""
    results["list_users"] = ops.list_users(config(), {
        "top": 3, "select": "id,displayName,userPrincipalName,accountEnabled"}, ci)
    results["get_user"] = ops.get_user(config(), {
        "user": alicia["id"], "select": "id,displayName,userPrincipalName,accountEnabled"}, ci)
    results["list_user_sign_ins"] = ops.list_user_sign_ins(config(), {
        "user": alicia["userPrincipalName"], "top": 3}, ci)
    results["list_directory_audits"] = ops.list_directory_audits(config(), {"top": 3}, ci)
    risky = ops.get_risky_users_list(config(), {"top": 5}, ci)
    results["get_risky_users_list"] = risky
    results["list_risk_detections"] = ops.list_risk_detections(config(), {"top": 3}, ci)
    groups = ops.get_groups(config(), {"top": 3}, ci)
    results["get_groups"] = groups
    if groups.get("value"):
        results["get_group_users"] = ops.get_group_users(config(), {
            "groupID": groups["value"][0]["id"], "top": 3}, ci)
    results["get_all_named_locations"] = ops.get_all_named_locations(config(), {
        "top": 5, "includeCount": True}, ci)
    policies = ops.list_conditional_access_policies(config(), {"top": 5}, ci)
    results["list_conditional_access_policies"] = policies
    if policies.get("value"):
        results["get_conditional_access_policy"] = ops.get_conditional_access_policy(config(), {
            "policyID": policies["value"][0]["id"]}, ci)
    if risky.get("value"):
        results["get_risky_user_details"] = ops.get_risky_user_details(config(), {
            "riskyUserID": risky["value"][0]["id"]}, ci)
    results["execute_api_request"] = ops.execute_api_request(config(), {
        "method": "GET", "endpoint": "/v1.0/users", "params": {"$top": "1"}}, ci)
    return {"risky": risky}


def run_writes(ops, ci, results: dict[str, Any], cara: dict[str, Any]) -> None:
    """Scratch-target writes. Each change is restored in a finally block."""
    # Sign-in blocking is exercised on the scratch user that holds no directory role: Graph
    # refused accountEnabled=false on the other scratch user (see the report), so the
    # block/unblock pair always targets the role-free account.
    try:
        results["disable_user"] = ops.disable_user(config(), {"user": cara["id"]}, ci)
    finally:
        results["enable_user"] = ops.enable_user(config(), {"user": cara["id"]}, ci)

    results["reset_user_password"] = ops.reset_user_password(config(), {
        "user": cara["id"], "revokeSessions": True}, ci)
    results["revoke_user_sessions"] = ops.revoke_user_sessions(config(), {"user": cara["id"]}, ci)

    # Risk actions on the role-free scratch user. dismiss and confirmSafe on a user with no
    # risk record are no-ops; confirmCompromised is followed by confirmSafe and dismiss so the
    # scratch user ends with no risk state.
    results["confirm_risky_user_compromised"] = ops.confirm_risky_user_compromised(
        config(), {"userIds": cara["id"]}, ci)
    results["confirm_risky_user_safe"] = ops.confirm_risky_user_safe(config(), {"userIds": cara["id"]}, ci)
    results["dismiss_risky_user"] = ops.dismiss_risky_user(config(), {"userIds": cara["id"]}, ci)

    # A conditional access policy in the disabled state (no enforcement) scoped to the scratch
    # user, so get_conditional_access_policy has a live object to read. Deleted afterwards.
    policy = ops.execute_api_request(config(), {
        "method": "POST", "endpoint": "/v1.0/identity/conditionalAccess/policies",
        "body": {"displayName": "fsr-probe-ca-" + uuid.uuid4().hex[:8], "state": "disabled",
                 "conditions": {"users": {"includeUsers": [cara["id"]]},
                                "applications": {"includeApplications": ["All"]},
                                "clientAppTypes": ["all"]},
                 "grantControls": {"operator": "OR", "builtInControls": ["block"]}}}, ci)
    _wait_until_readable(ops, ci, "/v1.0/identity/conditionalAccess/policies/" + policy["id"])
    try:
        results["get_conditional_access_policy"] = ops.get_conditional_access_policy(
            config(), {"policyID": policy["id"]}, ci)
    finally:
        ops.execute_api_request(config(), {
            "method": "DELETE", "endpoint": "/v1.0/identity/conditionalAccess/policies/" + policy["id"]}, ci)

    probe_name = "fsr-probe-" + uuid.uuid4().hex[:8]
    location = ops.create_ip_range_location(config(), {
        "name": probe_name, "isTrusted": False, "ipv4Ranges": "198.51.100.0/24"}, ci)
    results["create_ip_range_location"] = location
    _wait_until_readable(ops, ci, "/v1.0/identity/conditionalAccess/namedLocations/" + location["id"])
    try:
        results["block_new_ips"] = ops.block_new_ips(config(), {
            "namedLocationID": location["id"], "ipv4Ranges": "198.51.100.7/32"}, ci)
        results["unblock_new_ips"] = ops.unblock_new_ips(config(), {
            "namedLocationID": location["id"], "ipv4Ranges": "198.51.100.7/32"}, ci)
    finally:
        ops.execute_api_request(config(), {
            "method": "DELETE", "endpoint": "/v1.0/identity/conditionalAccess/namedLocations/" + location["id"]},
            ci)


def _wait_until_readable(ops, ci, endpoint: str, attempts: int = 20, pause: float = 3.0) -> None:
    """A new conditional access object is not readable by id for a few seconds after the POST returns."""
    import time
    for _ in range(attempts):
        try:
            ops.execute_api_request(config(), {"method": "GET", "endpoint": endpoint}, ci)
            return
        except sdk_stubs.ConnectorError:
            time.sleep(pause)
    raise SystemExit("probe object never became readable by id")


def _remove_leftover_probes(ops, ci) -> None:
    """Delete probe named locations and policies a failed earlier run left behind (display name fsr-probe-*)."""
    leftovers = [
        ("namedLocations", ops.get_all_named_locations(config(), {"top": 100}, ci).get("value", [])),
        ("policies", ops.list_conditional_access_policies(config(), {"top": 100}, ci).get("value", [])),
    ]
    for kind, rows in leftovers:
        for row in rows:
            if str(row.get("displayName", "")).startswith("fsr-probe-"):
                ops.execute_api_request(config(), {
                    "method": "DELETE",
                    "endpoint": "/v1.0/identity/conditionalAccess/{0}/{1}".format(kind, row["id"])}, ci)
                print("removed leftover probe {0}".format(kind))


def run_errors(ops, ci, errors: dict[str, str]) -> None:
    """Live error cases. Each records the Graph message or the auth failure."""
    cases = {
        "graph-404-not-found": lambda: ops.get_user(config(), {"user": "00000000-0000-0000-0000-000000000000"}, ci),
        "graph-403-forbidden": lambda: ops.execute_api_request(config(), {
            "method": "GET", "endpoint": "/v1.0/security/secureScores"}, ci),
        "graph-400-bad-filter": lambda: ops.execute_api_request(config(), {
            "method": "GET", "endpoint": "/v1.0/users", "params": {"$filter": "notAProperty eq 'x'"}}, ci),
        "aadsts-7000215-invalid-secret": lambda: ops.list_users(config(secret="not-the-secret"), {"top": 1}, ci),
    }
    for name, call in cases.items():
        try:
            call()
            raise SystemExit("error case {0} unexpectedly succeeded".format(name))
        except sdk_stubs.ConnectorError as err:
            errors[name] = str(err)
            print("error case {0}: captured".format(name))


ERROR_STATUS = {
    "graph-404-not-found": 404, "graph-403-forbidden": 403,
    "graph-400-bad-filter": 400, "aadsts-7000215-invalid-secret": 401,
}


def resanitise() -> int:
    """Rebuild the tracked mocks from the local raw captures, without calling the tenant."""
    for raw_file in sorted(SCRATCH.glob("*.json")):
        if raw_file.name.startswith("error-"):
            continue
        op = raw_file.stem
        write_json(OP_MOCKS / (op + ".json"), sanitize(json.loads(raw_file.read_text())))
        print("re-sanitised {0}".format(op))
    for raw_file in sorted(SCRATCH.glob("error-*.json")):
        name = raw_file.stem[len("error-"):]
        message = json.loads(raw_file.read_text())["message"]
        write_json(ERR_MOCKS / (name + ".json"), {
            "_provenance": "live-captured (sanitised)",
            "_status": ERROR_STATUS[name], **sanitize(error_envelope(message))})
        print("re-sanitised error {0}".format(name))
    return 0


def main() -> int:
    if "--resanitise" in sys.argv:
        return resanitise()
    sdk_stubs.install()
    ops = sdk_stubs.module("operations")
    ci = {"connector_name": "microsoft-entra-id-v2", "connector_version": "1.0.0", "config_id": "capture"}
    results: dict[str, Any] = {}
    _remove_leftover_probes(ops, ci)
    alicia = _scratch_user(ops, ci, os.environ.get("ENTRA_SCRATCH_PREFIX_A", ""))
    cara = _scratch_user(ops, ci, os.environ.get("ENTRA_SCRATCH_PREFIX_B", ""))
    run_reads(ops, ci, results, alicia)
    run_writes(ops, ci, results, cara)
    errors: dict[str, str] = {}
    run_errors(ops, ci, errors)

    for op, raw in results.items():
        write_json(SCRATCH / (op + ".json"), raw, tracked=False)
        write_json(OP_MOCKS / (op + ".json"), sanitize(raw))
        print("captured {0}".format(op))

    for name, message in errors.items():
        write_json(SCRATCH / ("error-" + name + ".json"), {"message": message}, tracked=False)
        write_json(ERR_MOCKS / (name + ".json"), {
            "_provenance": "live-captured (sanitised)",
            "_status": ERROR_STATUS[name], **sanitize(error_envelope(message))})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
