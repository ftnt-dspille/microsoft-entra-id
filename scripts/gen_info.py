"""Regenerate info.json's ``operations`` block from the typed input models.

The parameter list of every operation is derived from its pydantic input model
in ``typed/microsoft_entra_id.py``, so the FortiSOAR form cannot drift
from what the code validates. The ``configuration`` block, the connector
metadata and the icon fields are kept from the existing info.json.

Usage (repo root)::

    .venv/bin/python scripts/gen_info.py          # rewrite info.json
    .venv/bin/python scripts/gen_info.py --check  # exit 1 if info.json is stale
"""
from __future__ import annotations

import argparse
import json
import sys
import types
import typing
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, RootModel

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from typed.microsoft_entra_id import OPERATION_MODELS  # noqa: E402

INFO = REPO / "info.json"
MOCKS = REPO / "mocks" / "microsoft_entra_id"
VERSION = "1.0.4"
NAME = "microsoft-entra-id-v2"
LABEL = "Microsoft Entra ID v2"

#: op -> (title, description, category)
OPS: dict[str, tuple[str, str, str]] = {
    "get_user": ("Get User", "Retrieves one user from Microsoft Entra ID by object ID or user principal name, with optional field selection.", "identity"),
    "list_users": ("List Users", "Lists users in the tenant, with optional OData filter, field selection, paging and count.", "identity"),
    "disable_user": ("Disable User", "Blocks sign-in for a user by setting accountEnabled to false. Existing sessions are not revoked; run Revoke User Sessions too if needed.", "identity"),
    "enable_user": ("Enable User", "Allows sign-in again for a user by setting accountEnabled to true.", "identity"),
    "reset_user_password": ("Reset User Password", "Forces a password change at the user's next sign-in and, by default, revokes their sign-in sessions. No password is generated, sent or returned.", "identity"),
    "revoke_user_sessions": ("Revoke User Sessions", "Invalidates all refresh tokens issued to applications for a user.", "identity"),
    "list_user_sign_ins": ("List User Sign-ins", "Lists sign-in events for one user from the Entra sign-in logs. Requires AuditLog.Read.All.", "identity"),
    "list_directory_audits": ("List Directory Audit Logs", "Lists Entra directory audit events, with an optional start time and OData filter. Requires AuditLog.Read.All.", "identity"),
    "get_risky_users_list": ("Get Risky Users List", "Lists users flagged by Entra ID Protection, with optional OData filter and paging. Requires IdentityRiskyUser.Read.All and an Entra ID P2 licence.", "identity"),
    "get_risky_user_details": ("Get Risky User Details", "Fetches one risky user from Entra ID Protection by its ID.", "identity"),
    "list_risk_detections": ("List Risk Detections", "Lists Entra ID Protection risk detections, with optional OData filter and paging. Requires IdentityRiskEvent.Read.All.", "identity"),
    "confirm_risky_user_compromised": ("Confirm Risky User Compromised", "Marks one or more risky users as confirmed compromised (riskyUsers confirmCompromised). Requires IdentityRiskyUser.ReadWrite.All.", "identity"),
    "confirm_risky_user_safe": ("Confirm Risky User Safe", "Marks one or more risky users as confirmed safe (riskyUsers confirmSafe). Requires IdentityRiskyUser.ReadWrite.All.", "identity"),
    "dismiss_risky_user": ("Dismiss Risky User", "Dismisses the risk on one or more users (riskyUsers dismiss). Requires IdentityRiskyUser.ReadWrite.All.", "identity"),
    "get_groups": ("Get Groups", "Lists groups in the tenant, with optional OData filter and paging.", "identity"),
    "get_group_users": ("Get Group Members", "Lists the members of one group.", "identity"),
    "get_all_named_locations": ("Get All Named Locations", "Lists conditional access named locations, optionally filtered by display name.", "identity"),
    "create_ip_range_location": ("Create IP Named Location", "Creates a conditional access IP named location from IPv4 and IPv6 CIDR ranges.", "identity"),
    "block_new_ips": ("Block New IP Ranges", "Adds IPv4 and IPv6 CIDR ranges to an untrusted IP named location, so conditional access can block them.", "identity"),
    "unblock_new_ips": ("Unblock IP Ranges", "Removes IPv4 and IPv6 CIDR ranges from an untrusted IP named location.", "identity"),
    "list_conditional_access_policies": ("List Conditional Access Policies", "Lists conditional access policies, with optional OData filter and paging. Requires Policy.Read.All.", "identity"),
    "get_conditional_access_policy": ("Get Conditional Access Policy", "Fetches one conditional access policy by ID.", "identity"),
    "execute_api_request": ("Execute Graph API Request", "Calls any Microsoft Graph v1.0 or beta path with the connector's own authentication. Use for endpoints that have no dedicated operation.", "identity"),
}

#: Dropdown operations: the step editor calls them to fill a picker. Hidden from the palette.
CHOICE_OPS: dict[str, str] = {
    "list_user_choices": "Dropdown: user principal names",
    "list_group_choices": "Dropdown: groups",
    "list_named_location_choices": "Dropdown: named location names",
    "list_named_location_id_choices": "Dropdown: named locations (with ids)",
    "list_conditional_access_policy_choices": "Dropdown: conditional access policies",
    "list_risky_user_choices": "Dropdown: risky users",
}
OPS.update({op: (title, "Returns the choices for a dropdown in the playbook editor. Not a playbook action.",
                 "identity") for op, title in CHOICE_OPS.items()})

#: (operation, parameter) -> the picker that replaces the plain text field. The value is what the
#: operation needs: ids for id pickers ("label [id]", the id is stripped in the typed models).
DYNAMIC: dict[tuple[str, str], dict[str, Any]] = {
    ("get_user", "user"): {"type": "select", "apiOperation": "list_user_choices"},
    ("disable_user", "user"): {"type": "select", "apiOperation": "list_user_choices"},
    ("enable_user", "user"): {"type": "select", "apiOperation": "list_user_choices"},
    ("reset_user_password", "user"): {"type": "select", "apiOperation": "list_user_choices"},
    ("revoke_user_sessions", "user"): {"type": "select", "apiOperation": "list_user_choices"},
    ("list_user_sign_ins", "user"): {"type": "select", "apiOperation": "list_user_choices"},
    ("get_risky_user_details", "riskyUserID"): {"type": "select", "apiOperation": "list_risky_user_choices"},
    ("confirm_risky_user_compromised", "userIds"): {"type": "multiselect", "apiOperation": "list_risky_user_choices"},
    ("confirm_risky_user_safe", "userIds"): {"type": "multiselect", "apiOperation": "list_risky_user_choices"},
    ("dismiss_risky_user", "userIds"): {"type": "multiselect", "apiOperation": "list_risky_user_choices"},
    ("get_group_users", "groupID"): {"type": "select", "apiOperation": "list_group_choices"},
    ("get_all_named_locations", "name"): {"type": "select", "apiOperation": "list_named_location_choices"},
    ("block_new_ips", "namedLocationID"): {"type": "select", "apiOperation": "list_named_location_id_choices"},
    ("unblock_new_ips", "namedLocationID"): {"type": "select", "apiOperation": "list_named_location_id_choices"},
    ("get_conditional_access_policy", "policyID"): {"type": "select",
                                                     "apiOperation": "list_conditional_access_policy_choices"},
}

#: Fields shown only for some values of a select (the step editor's onchange block).
BODY_METHODS = ("POST", "PATCH", "PUT")

_SCALAR = {str: "text", int: "number", bool: "checkbox"}


def _unwrap_optional(annotation: Any) -> tuple[Any, bool]:
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0], True
    return annotation, False


def _parameter(name: str, field: Any) -> dict[str, Any]:
    annotation, optional = _unwrap_optional(field.annotation)
    required = field.is_required() and not optional
    base = {
        "title": name,
        "name": name,
        "required": required,
        "visible": True,
        "editable": True,
        "value": None,
        "tooltip": (field.description or name),
    }
    if get_origin(annotation) is Literal:
        base["type"] = "select"
        base["options"] = list(get_args(annotation))
    elif annotation in _SCALAR:
        base["type"] = _SCALAR[annotation]
    elif get_origin(annotation) is typing.Annotated:
        base["type"] = "text"
    else:
        base["type"] = "textarea"
    base["title"] = _TITLES.get(name, name)
    return base


_TITLES = {
    "incidentID": "Incident ID", "alertID": "Alert ID", "assignedTo": "Assigned To",
    "customTags": "Custom Tags", "resolvingComment": "Resolving Comment", "expandAlerts": "Expand Alerts",
    "includeCount": "Include Count", "getAllRecords": "Get All Records", "orderBy": "Order By",
    "top": "Top", "skip": "Skip", "filter": "Filter", "query": "Query", "timespan": "Timespan",
    "method": "Method", "endpoint": "Endpoint", "params": "Query Parameters", "body": "Body",
    "status": "Status", "classification": "Classification", "determination": "Determination",
    "user": "User", "select": "Select", "since": "Since", "revokeSessions": "Revoke Sessions",
    "riskyUserID": "Risky User ID", "userIds": "User IDs", "groupID": "Group ID", "policyID": "Policy ID",
    "namedLocationID": "Named Location ID", "ipv4Ranges": "IPv4 Ranges", "ipv6Ranges": "IPv6 Ranges",
    "isTrusted": "Is Trusted", "getAllRecords": "Get All Records", "includeCount": "Include Count",
    "name": "Name",
}


def _operation_parameters(op: str, inp: type[BaseModel]) -> list[dict[str, Any]]:
    params = []
    for name, field in inp.model_fields.items():
        built = _parameter(name, field)
        built.update(DYNAMIC.get((op, name), {}))
        params.append(built)
    if op == "execute_api_request":
        body = next(p for p in params if p["name"] == "body")
        params = [p for p in params if p["name"] != "body"]
        method = next(p for p in params if p["name"] == "method")
        method["onchange"] = {m: [body] for m in BODY_METHODS}
    return params


def _schema_skeleton(value: Any) -> Any:
    """A response sample reduced to its shape: scalars blanked by type, one sample
    element kept per array. This is the output_schema format the field picker reads."""
    if isinstance(value, dict):
        return {k: _schema_skeleton(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_schema_skeleton(value[0])] if value else []
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return 0
    if value is None:
        return None
    return ""


def _blank(annotation: Any) -> Any:
    """The blank value of a typed field: the shape the model declares, no sample data."""
    annotation, _ = _unwrap_optional(annotation)
    origin = get_origin(annotation)
    if origin is list:
        args = get_args(annotation)
        return [_blank(args[0])] if args else []
    if origin is dict or annotation is dict:
        return {}
    if annotation is bool:
        return False
    if annotation in (int, float):
        return 0
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return {(f.alias or n): _blank(f.annotation) for n, f in annotation.model_fields.items()}
    return ""


def _fill_empty(schema: Any, model: type[BaseModel]) -> Any:
    """A mock that holds an empty list has no item to read its shape from, so the item
    comes from the typed output model instead (the declared fields only)."""
    if issubclass(model, RootModel):
        return _blank(model.model_fields["root"].annotation) if schema == [] else schema
    if isinstance(schema, dict):
        for name, field in model.model_fields.items():
            key = field.alias or name
            if schema.get(key) == []:
                schema[key] = _blank(field.annotation)
    return schema


def _output_schema(op: str) -> Any | None:
    mock = MOCKS / (op + ".json")
    if not mock.exists():
        return None
    schema = _schema_skeleton(json.loads(mock.read_text()))
    return _fill_empty(schema, OPERATION_MODELS[op][1])


def build_operations() -> list[dict[str, Any]]:
    ops = []
    for op, (inp, _out) in OPERATION_MODELS.items():
        if op not in OPS:
            raise SystemExit("no title for operation " + op)
        title, description, category = OPS[op]
        ops.append({
            "title": title,
            "description": description,
            "operation": op,
            "category": category,
            "annotation": op,
            "visible": op not in CHOICE_OPS,
            "parameters": _operation_parameters(op, inp),
            "open": False,
        })
        schema = _output_schema(op)
        if schema is not None:
            ops[-1]["output_schema"] = schema
    return ops


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if info.json is stale")
    args = parser.parse_args(argv)
    info = json.loads(INFO.read_text())
    info["name"] = NAME
    info["label"] = LABEL
    info["version"] = VERSION
    info["operations"] = build_operations()
    rendered = json.dumps(info, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if INFO.read_text() != rendered:
            print("info.json is stale: run scripts/gen_info.py", file=sys.stderr)
            return 1
        return 0
    INFO.write_text(rendered)
    print("wrote {0} operations to info.json".format(len(info["operations"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
