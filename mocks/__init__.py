"""Mock fixtures for the microsoft-entra-id-v2 connector (1.0.0).

A connector step's ``mock_result`` is returned verbatim under ``--mock``, so
each success fixture is the op's raw return payload (the Graph JSON body, or
the value the operation returns), never an envelope.

Success fixtures are live captures from the tenant, sanitised by
``tools/capture_entra_id.py`` (tenant and client ids, UPNs, IPv4 addresses,
host names and timestamp dates are replaced). Error fixtures record their
provenance in ``_provenance``: live where the tenant produced the error,
synthetic where no live trigger was available (429 throttling, a rejected
token mid-flight, an unknown app).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_MOCKS_DIR = Path(__file__).resolve().parent

#: op -> fixture path (relative to this directory).
MOCK_FIXTURES: dict[str, str] = {
    "get_user": "microsoft_entra_id/get_user.json",
    "list_users": "microsoft_entra_id/list_users.json",
    "disable_user": "microsoft_entra_id/disable_user.json",
    "enable_user": "microsoft_entra_id/enable_user.json",
    "reset_user_password": "microsoft_entra_id/reset_user_password.json",
    "revoke_user_sessions": "microsoft_entra_id/revoke_user_sessions.json",
    "list_user_sign_ins": "microsoft_entra_id/list_user_sign_ins.json",
    "list_directory_audits": "microsoft_entra_id/list_directory_audits.json",
    "get_risky_users_list": "microsoft_entra_id/get_risky_users_list.json",
    "get_risky_user_details": "microsoft_entra_id/get_risky_user_details.json",
    "list_risk_detections": "microsoft_entra_id/list_risk_detections.json",
    "confirm_risky_user_compromised": "microsoft_entra_id/confirm_risky_user_compromised.json",
    "confirm_risky_user_safe": "microsoft_entra_id/confirm_risky_user_safe.json",
    "dismiss_risky_user": "microsoft_entra_id/dismiss_risky_user.json",
    "get_groups": "microsoft_entra_id/get_groups.json",
    "get_group_users": "microsoft_entra_id/get_group_users.json",
    "get_all_named_locations": "microsoft_entra_id/get_all_named_locations.json",
    "create_ip_range_location": "microsoft_entra_id/create_ip_range_location.json",
    "block_new_ips": "microsoft_entra_id/block_new_ips.json",
    "unblock_new_ips": "microsoft_entra_id/unblock_new_ips.json",
    "list_conditional_access_policies": "microsoft_entra_id/list_conditional_access_policies.json",
    "get_conditional_access_policy": "microsoft_entra_id/get_conditional_access_policy.json",
    "execute_api_request": "microsoft_entra_id/execute_api_request.json",
    "list_user_choices": "microsoft_entra_id/list_user_choices.json",
    "list_group_choices": "microsoft_entra_id/list_group_choices.json",
    "list_named_location_choices": "microsoft_entra_id/list_named_location_choices.json",
    "list_named_location_id_choices": "microsoft_entra_id/list_named_location_id_choices.json",
    "list_conditional_access_policy_choices": "microsoft_entra_id/list_conditional_access_policy_choices.json",
    "list_risky_user_choices": "microsoft_entra_id/list_risky_user_choices.json",
}

#: Graph error envelopes, keyed by the status they represent.
ERROR_FIXTURES: dict[str, str] = {
    "graph-400-bad-filter": "errors/graph-400-bad-filter.json",
    "graph-401-invalid-token": "errors/graph-401-invalid-token.json",
    "graph-403-forbidden": "errors/graph-403-forbidden.json",
    "graph-404-not-found": "errors/graph-404-not-found.json",
    "graph-429-throttled": "errors/graph-429-throttled.json",
    "aadsts-7000215-invalid-secret": "errors/aadsts-7000215-invalid-secret.json",
    "aadsts-700016-app-not-found": "errors/aadsts-700016-app-not-found.json",
}


def load_mock(op: str) -> Any:
    """Load one op's success fixture."""
    try:
        rel = MOCK_FIXTURES[op]
    except KeyError:
        raise KeyError(f"no mock fixture for {op}; known ops: {sorted(MOCK_FIXTURES)}") from None
    return json.loads((_MOCKS_DIR / rel).read_text())


def mock_result_json(op: str) -> str:
    """The fixture as the exact JSON text for a step's ``mock_result`` block."""
    return json.dumps(load_mock(op))


def load_error_fixture(key: str) -> dict[str, Any]:
    """Load one error envelope (``_provenance`` and ``_status`` included)."""
    try:
        rel = ERROR_FIXTURES[key]
    except KeyError:
        raise KeyError(f"no error fixture {key}; known: {sorted(ERROR_FIXTURES)}") from None
    return json.loads((_MOCKS_DIR / rel).read_text())
