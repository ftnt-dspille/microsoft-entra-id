#!/usr/bin/env python3
"""Seed the Entra live test: resolve the scratch user, one alert and a named location, idempotently.

Writes scratch/seed.json (gitignored) for the live harness. The file holds object IDs and names from the
lab tenant, so it never goes into tracked files. Re-running changes nothing that already exists.

Usage (through make, which loads the app credentials with envrun):
    make seed INSTANCE=<pyfsr-alias> ENTRA_SCRATCH_PREFIX_B=<first name>

Environment:
    PYFSR_INSTANCE / --instance       box alias (required; no default)
    ENTRA_SCRATCH_PREFIX_B            UPN prefix of the scratch user the approval branches flag
    ENTRA_PROTECTED_PREFIXES          comma-separated UPN prefixes that must never be written to
    ENTRA_CONFIG                      configuration name on the box (default "M365 Lab")

The scratch user is the only user the live spec writes to. The seed refuses a protected prefix outright.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SEED = REPO / "scratch" / "seed.json"
CONN = "microsoft-entra-id-v2"
GRAPH_SECURITY = "microsoft-graph-api-security-v2"
LOCATION_NAME = "fsr-live-scratch-location"
MISSING_LOCATION_NAME = "fsr-live-missing-location"


def _data(client, connector: str, op: str, params: dict, config: str | None = None):
    out = client.connectors.execute(connector, op, version=client.connectors.resolve_version(connector),
                                    config=config, params=params)
    status = getattr(out, "status", None)
    if str(status or "Success").lower() != "success":
        raise SystemExit("seed refused: %s returned %s" % (op, getattr(out, "message", None) or status))
    return getattr(out, "data", out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--instance", default=os.environ.get("PYFSR_INSTANCE", ""))
    args = ap.parse_args(argv)
    if not args.instance:
        ap.error("needs --instance or PYFSR_INSTANCE (no default box)")
    prefix_b = os.environ.get("ENTRA_SCRATCH_PREFIX_B", "")
    protected = [p.lower() for p in os.environ.get("ENTRA_PROTECTED_PREFIXES", "").split(",") if p]
    config = os.environ.get("ENTRA_CONFIG", "M365 Lab")
    if not prefix_b:
        print("seed: set ENTRA_SCRATCH_PREFIX_B to the scratch user's UPN prefix", file=sys.stderr)
        return 2
    if "bob" not in protected:
        print("seed refused: ENTRA_PROTECTED_PREFIXES must include bob", file=sys.stderr)
        return 2
    if any(prefix_b.lower().startswith(p) for p in protected):
        print("seed refused: the scratch prefix is a protected prefix", file=sys.stderr)
        return 2

    from pyfsr.instances import InstanceRegistry

    client = InstanceRegistry.load().client(args.instance)
    cfg = client.connectors.resolve_config(CONN, config)
    if not cfg:
        print("seed: configuration %r is not on the box (create it first, see README)" % config, file=sys.stderr)
        return 2

    users = _data(client, CONN, "list_users", {
        "filter": "startswith(userPrincipalName,'%s')" % prefix_b,
        "select": "id,userPrincipalName", "top": 1}, cfg).get("value", [])
    if not users:
        print("seed: no user with that prefix on the tenant", file=sys.stderr)
        return 1
    upn = users[0]["userPrincipalName"]
    if any(upn.lower().startswith(p) for p in protected):
        print("seed refused: the resolved user is protected", file=sys.stderr)
        return 2

    alerts = _data(client, GRAPH_SECURITY, "get_security_alerts", {"top": 1}).get("value", [])
    if not alerts:
        print("seed: no security alert to use for the close-out comment", file=sys.stderr)
        return 1

    locations = _data(client, CONN, "get_all_named_locations", {"top": 200}, cfg).get("value", [])
    if not any(loc.get("displayName") == LOCATION_NAME for loc in locations):
        _data(client, CONN, "create_ip_range_location", {
            "name": LOCATION_NAME, "isTrusted": False, "ipv4Ranges": "198.51.100.0/24"}, cfg)

    seed = json.loads(SEED.read_text()) if SEED.is_file() else {}
    seed.update({
        "scratch_b_id": users[0]["id"],
        "scratch_b_upn": upn,
        "alert_id": alerts[0]["id"],
        "named_location_name": LOCATION_NAME,
        "missing_location_name": MISSING_LOCATION_NAME,
    })
    SEED.parent.mkdir(parents=True, exist_ok=True)
    SEED.write_text(json.dumps(seed, indent=2) + "\n", encoding="utf-8")
    print("seeded %s (scratch user, alert, named location)" % SEED)
    return 0


if __name__ == "__main__":
    sys.exit(main())
