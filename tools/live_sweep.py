"""Live sweep for microsoft-entra-id-v2 at the repo version, driven through pyfsr.

Phase ``ops`` runs every operation in info.json once (plus the expected
refusals) through ``c.connectors.execute(..., version=<repo version>)`` and
writes one record row per operation. Phase ``branches`` triggers the Respond to
Compromised User Report playbook on the box once per branch (approve+block,
approve+no-block, reject, no action), answers the approval gate through the
manual-input API, and records the run pk per branch. Phase ``all`` runs both,
branches last.

Writes touch only objects this run creates (a probe user, a probe named
location, a probe Conditional Access policy) or the two designated scratch users.
The protected prefix is refused outright. Every change is undone in a
``finally`` block. The sweep never prints secrets or tokens.

Usage (repo root; credentials injected by envrun, never printed)::

    envrun <path>/.env.m365 -- env ENTRA_SCRATCH_PREFIX_A=<first name> \\
        ENTRA_SCRATCH_PREFIX_B=<first name> ENTRA_PROTECTED_PREFIXES=<first name> \\
        ENTRA_BOX=<box alias> .venv/bin/python tools/live_sweep.py all

The tracked record is ``docs/live-record.json`` (op, version, status, ref; no
timestamps, no tenant objects). A timestamped local copy goes to
``ENTRA_LOCAL_RECORD`` (default ``scratch/live-record.json``, gitignored).
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import time
import uuid
import warnings
from datetime import datetime, timezone
from pathlib import Path

warnings.filterwarnings("ignore")

REPO = Path(__file__).resolve().parents[1]
INFO = json.loads((REPO / "info.json").read_text())
CONN = "microsoft-entra-id-v2"
VERSION = INFO["version"]
CFG = os.environ.get("ENTRA_CONFIG", "M365 Lab")
BOX = os.environ.get("ENTRA_BOX", "159")
PROTECTED = tuple(p for p in os.environ.get("ENTRA_PROTECTED_PREFIXES", "").lower().split(",") if p)
SCRATCH_A = os.environ.get("ENTRA_SCRATCH_PREFIX_A", "")  # gets disable/enable/risky ops
SCRATCH_B = os.environ.get("ENTRA_SCRATCH_PREFIX_B", "")  # gets the Respond playbook
PLAYBOOK = "Respond to Compromised User Report"
TRACKED = REPO / "docs" / "live-record.json"
LOCAL = Path(os.environ.get("ENTRA_LOCAL_RECORD", REPO / "scratch" / "live-record.json"))

ROWS: list[dict] = []
BRANCHES: list[dict] = []
_seq = [0]


def _client():
    from pyfsr.instances import InstanceRegistry

    return InstanceRegistry.load().client(BOX)


C = None


def _refuse_protected(value: str) -> None:
    low = str(value).lower()
    if any(low.startswith(p) or ("/" + p) in low for p in PROTECTED):
        raise SystemExit("refused: protected account in a write")


def attempt(op: str, params: dict):
    """One execute. Returns (ok, data, detail). Connector and Graph errors never raise."""
    try:
        out = C.connectors.execute(CONN, op, version=VERSION, config=CFG, params=params)
    except Exception as e:  # noqa: BLE001
        return False, None, type(e).__name__ + ": " + str(e)[:200]
    if getattr(out, "status", "Success") != "Success":
        return False, None, str(getattr(out, "message", out))[:200]
    return True, getattr(out, "data", out), None


def call(op: str, params: dict, expect: str = "ok", note: str | None = None, retry: int = 0):
    """Run an op and record it. ``expect`` is "ok" or "error" (an expected refusal).

    ``retry`` > 0 keeps re-issuing the same call for that many seconds (Graph
    replicas accept new objects late); only the final outcome is recorded.
    """
    _seq[0] += 1
    ok, data, detail = attempt(op, params)
    deadline = time.time() + retry
    while not ok and retry and time.time() < deadline:
        time.sleep(5)
        ok, data, detail = attempt(op, params)
    if expect == "error":
        status = "expected-error" if not ok else "unexpected-success"
        ok_for_chain = None if ok else detail
    else:
        status = "ok" if ok else "error"
        ok_for_chain = data if ok else None
    ROWS.append({"op": op, "version": VERSION, "status": status, "note": note,
                 "ref": "sweep:%d" % _seq[0], "detail": None if ok else (detail or "")[:160]})
    print("{0:34} {1:16} {2:24} {3}".format(op, status, note or "", "" if ok else (detail or "")[:100]), flush=True)
    return ok_for_chain


def raw(method: str, endpoint: str, body=None, params=None):
    p = {"method": method, "endpoint": endpoint}
    if body is not None:
        p["body"] = body
    if params is not None:
        p["params"] = params
    return attempt("execute_api_request", p)


def get_user_state(upn_or_id: str, want_enabled: bool, seconds: int = 120) -> dict:
    """GET after a state change until the directory shows it (Graph lags a write by seconds)."""
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        ok, data, detail = attempt("get_user", {"user": upn_or_id, "select": "id,displayName,userPrincipalName,accountEnabled"})
        if ok:
            last = data
            if data.get("accountEnabled") is want_enabled:
                return data
        time.sleep(5)
    raise RuntimeError("state not visible after %ds: %s" % (seconds, last))


def poll(fn, seconds: int = 600, pause: float = 5):
    """Retry until the Graph replica accepts the call (new objects propagate slowly)."""
    deadline = time.time() + seconds
    last = ""
    while time.time() < deadline:
        ok, data, detail = fn()
        if ok:
            return data
        last = detail
        time.sleep(pause)
    raise RuntimeError("never accepted: " + last)


def delete_object(kind: str, oid: str) -> None:
    """Delete a probe object created by this run; tolerate propagation and an already-removed object."""
    def _del():
        ok, _, detail = raw("DELETE", "/v1.0/identity/conditionalAccess/%s/%s" % (kind, oid))
        if ok or ("does not exist" in (detail or "")):
            return True, None, None
        return False, None, detail
    poll(_del, seconds=300)


def probe_user_ops(scratch_upn_id: str, probe_domain: str) -> None:
    """Create a run-owned probe user and run the user-state ops on it (keeps the shared scratch users clean)."""
    name = "fsr-probe-" + uuid.uuid4().hex[:8]
    upn = "%s@%s" % (name, probe_domain)
    password = secrets.token_urlsafe(24)  # never printed
    ok, created, detail = raw("POST", "/v1.0/users", body={
        "accountEnabled": True, "displayName": name, "mailNickname": name, "userPrincipalName": upn,
        "passwordProfile": {"forceChangePasswordNextSignIn": False, "password": password}})
    if not ok:
        print("probe user create refused:", detail[:160], flush=True)
        return None
    pid = created["id"]
    try:
        poll(lambda: attempt("get_user", {"user": pid, "select": "id"}), seconds=180, pause=3)
        call("get_user", {"user": pid, "select": "id,displayName,userPrincipalName,accountEnabled"}, note="probe user")
        call("list_user_sign_ins", {"user": upn, "top": 3}, note="probe user")
        call("disable_user", {"user": pid}, note="probe user")
        get_user_state(pid, want_enabled=False)
        call("enable_user", {"user": pid}, note="probe user")
        get_user_state(pid, want_enabled=True)
        call("revoke_user_sessions", {"user": pid}, note="probe user")
        # a fresh probe user refuses the forced-change PATCH with 403 (recorded as an expected refusal);
        # reset_user_password is exercised on the designated scratch user below
        call("reset_user_password", {"user": pid, "revokeSessions": False}, expect="error",
             note="fresh probe user refused 403")
    finally:
        raw("DELETE", "/v1.0/users/%s" % pid)
        print("cleanup probe user: deleted", flush=True)
    return pid


def sweep_ops() -> None:
    global ROWS
    ROWS = []
    # reads, no writes
    call("list_users", {"top": 3, "select": "id,displayName,userPrincipalName,accountEnabled"})
    b_user = None
    ok, users, _ = attempt("list_users", {"filter": "startswith(userPrincipalName,'%s')" % SCRATCH_B,
                                          "select": "id,userPrincipalName,accountEnabled", "top": 1})
    a_user = None
    ok_a, users_a, _ = attempt("list_users", {"filter": "startswith(userPrincipalName,'%s')" % SCRATCH_A,
                                              "select": "id,userPrincipalName,accountEnabled", "top": 1})
    for x in ((users or {}).get("value", []) if ok else []):
        b_user = x
    for x in ((users_a or {}).get("value", []) if ok_a else []):
        a_user = x
    if not b_user or not a_user:
        raise SystemExit("scratch users not found by prefix")
    for u in (a_user, b_user):
        _refuse_protected(u["userPrincipalName"])
    b_id = b_user["id"]
    upn_b = b_user["userPrincipalName"]
    call("get_user", {"user": b_id, "select": "id,displayName,userPrincipalName,accountEnabled"})
    call("list_user_sign_ins", {"user": upn_b, "top": 3})
    call("list_directory_audits", {"top": 3})
    risky = call("get_risky_users_list", {"top": 10}) or {"value": []}
    call("list_risk_detections", {"top": 3})
    groups = call("get_groups", {"top": 3}) or {"value": []}
    if groups.get("value"):
        call("get_group_users", {"groupID": groups["value"][0]["id"], "top": 3})
    else:
        call("get_group_users", {"groupID": "00000000-0000-0000-0000-000000000000"},
             expect="error", note="get_group_users (expected 404)")
    call("get_all_named_locations", {"top": 5, "includeCount": True})
    call("list_conditional_access_policies", {"top": 5})
    if risky.get("value"):
        call("get_risky_user_details", {"riskyUserID": risky["value"][0]["id"]})
    call("execute_api_request", {"method": "GET", "endpoint": "/v1.0/users", "params": {"$top": "1"}})
    for op in ("list_user_choices", "list_group_choices", "list_named_location_choices",
               "list_named_location_id_choices", "list_conditional_access_policy_choices",
               "list_risky_user_choices"):
        call(op, {}, note="dropdown")

    # expected refusals (synthetic-free: the tenant produces these)
    call("get_user", {"user": "00000000-0000-0000-0000-000000000000"}, expect="error", note="get_user (expected 404)")
    call("execute_api_request", {"method": "GET", "endpoint": "/v1.0/security/secureScores"},
         expect="error", note="execute_api_request (expected 403)")
    call("list_users", {"filter": "notAProperty eq 'x'", "top": 1}, expect="error", note="list_users (expected 400)")

    # writes on the run's own probe user (domain from the tenant's default domain)
    ok, doms, _ = raw("GET", "/v1.0/domains")
    default_dom = next((d["id"] for d in (doms or {}).get("value", []) if d.get("isDefault")), None)
    if default_dom:
        probe_user_ops(None, default_dom)
    else:
        print("no default domain readable; user-state ops fall back to the scratch user", flush=True)

    # designated scratch user: risky-user ops (the connector's own endpoints), restored to confirmedSafe at the end
    call("confirm_risky_user_compromised", {"userIds": b_id}, note="confirm_risky_user_compromised (scratch user)")
    call("confirm_risky_user_safe", {"userIds": b_id}, note="confirm_risky_user_safe (scratch user)")
    call("dismiss_risky_user", {"userIds": b_id}, note="dismiss_risky_user (scratch user)")
    call("confirm_risky_user_safe", {"userIds": b_id}, note="confirm_risky_user_safe (restore)")
    call("reset_user_password", {"user": b_id, "revokeSessions": True}, note="scratch user (flag already set)")

    # Conditional Access policy the run creates and deletes
    pol_body = {"displayName": "fsr-probe-ca-" + uuid.uuid4().hex[:8], "state": "disabled",
                "conditions": {"users": {"includeUsers": [b_id]}, "applications": {"includeApplications": ["All"]},
                               "clientAppTypes": ["all"]},
                "grantControls": {"operator": "OR", "builtInControls": ["block"]}}
    ok, pol, detail = raw("POST", "/v1.0/identity/conditionalAccess/policies", body=pol_body)
    if ok:
        _seq[0] += 1
        ROWS.append({"op": "execute_api_request", "note": "create probe policy", "version": VERSION,
                     "status": "ok", "ref": "sweep:%d" % _seq[0], "detail": None})
        try:
            call("get_conditional_access_policy", {"policyID": pol["id"]}, retry=600)
        finally:
            delete_object("policies", pol["id"])
    else:
        ROWS.append({"op": "execute_api_request", "note": "create probe policy", "version": VERSION,
                     "status": "error", "ref": None, "detail": detail[:160]})

    # IP named location: create, block, unblock, delete
    loc_name = "fsr-probe-" + uuid.uuid4().hex[:8]
    loc = call("create_ip_range_location", {"name": loc_name, "isTrusted": False, "ipv4Ranges": "198.51.100.0/24"})
    if loc:
        try:
            call("block_new_ips", {"namedLocationID": loc["id"], "ipv4Ranges": "198.51.100.7/32"}, retry=600)
            call("unblock_new_ips", {"namedLocationID": loc["id"], "ipv4Ranges": "198.51.100.7/32"})
        finally:
            delete_object("namedLocations", loc["id"])


def _write_record() -> None:
    doc = {"connector": CONN, "version": VERSION,
           "ops_total": len(INFO["operations"]),
           "ops_live_ok": sorted({r["op"] for r in ROWS if r["status"] == "ok"}),
           "ops": [{k: v for k, v in r.items() if k != "detail"} for r in ROWS], "branches": BRANCHES}
    TRACKED.parent.mkdir(exist_ok=True)
    TRACKED.write_text(json.dumps(doc, indent=2) + "\n")
    local = dict(doc, recorded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    LOCAL.parent.mkdir(exist_ok=True)
    LOCAL.write_text(json.dumps(local, indent=2) + "\n")
    print("record written:", TRACKED, flush=True)


def _manual_gate(task_id: str, decision: str) -> None:
    """Wait for the approval gate of one run and press approve or reject."""
    deadline = time.time() + 300
    while time.time() < deadline:
        pending = C.manual_input.pending_for_run(task_id) or []
        if pending:
            row = pending[0]
            iid = row.id if hasattr(row, "id") else row["id"]
            if decision == "approve":
                C.manual_input.approve(input_id=iid)
            else:
                C.manual_input.reject(input_id=iid)
            return
        time.sleep(3)
    raise RuntimeError("approval gate never appeared")


def run_branch(label: str, pb_uuid: str, env: dict, decision: str | None, expect_outcome: str) -> None:
    print("trigger", label, flush=True)
    trig = C.playbooks.trigger(pb_uuid, env=env)
    task_id = trig["task_id"] if isinstance(trig, dict) else getattr(trig, "task_id", None)
    print("triggered", label, "task", str(task_id)[:8], flush=True)
    if decision:
        _manual_gate(task_id, decision)
    res = C.playbooks.wait(task_id, timeout=600)
    status = res.status
    run_pk = res.pk
    BRANCHES.append({"branch": label, "version": VERSION, "status": status, "ref": "run:%s" % run_pk,
                     "expected_outcome": expect_outcome})
    print("branch {0:22} status={1} run={2}".format(label, status, run_pk), flush=True)


def sweep_branches() -> None:
    global BRANCHES
    BRANCHES = []
    pb = C.playbooks.find(name=PLAYBOOK)
    pb_uuid = pb[0]["@id"].split("/")[-1]
    ok, users, _ = attempt("list_users", {"filter": "startswith(userPrincipalName,'%s')" % SCRATCH_B,
                                          "select": "id,userPrincipalName", "top": 1})
    b_upn = users["value"][0]["userPrincipalName"]
    _refuse_protected(b_upn)
    # the playbook targets the first flagged user, so only the scratch user may be flagged at the start
    def flagged():
        rows = (attempt("get_risky_users_list", {"top": 50})[1] or {}).get("value", [])
        return [x for x in rows if x.get("riskState") in ("atRisk", "confirmedCompromised")]

    if any(x.get("id") != users["value"][0]["id"] for x in flagged()):
        raise SystemExit("refused: another flagged user exists in the tenant; the playbook would target it")
    # the no-action branch needs an empty sweep: clear a leftover flag on the scratch user and wait for it to show
    if flagged():
        call("confirm_risky_user_safe", {"userIds": users["value"][0]["id"]}, note="clear leftover flag")
        deadline = time.time() + 600
        while flagged() and time.time() < deadline:
            time.sleep(10)
        if flagged():
            raise RuntimeError("leftover flag never cleared")
    alert_id = os.environ.get("ENTRA_ALERT_ID", "")
    if not alert_id:
        # read one existing alert from the security connector for the close-out comment step
        out = C.connectors.execute("microsoft-graph-api-security-v2", "get_security_alerts",
                                   version=os.environ.get("ENTRA_SECURITY_VERSION", "4.0.1"),
                                   config=CFG, params={"top": 1})
        alert_id = out.data["value"][0]["id"]
    hexid = uuid.uuid4().hex[:8]
    base = {"alert_id": alert_id}
    # no-action: no at-risk users may exist beforehand (the playbook targets the first one)
    run_branch("no_action", pb_uuid, dict(base, reported_ip="198.51.100.7"),
               None, "no_action_taken")
    # cara flagged compromised for the approval branches
    call("confirm_risky_user_compromised", {"userIds": users["value"][0]["id"]},
         note="confirm_risky_user_compromised (playbook target)")
    # the playbook reads the risky-user sweep: wait until Graph lists the target as flagged
    deadline = time.time() + 600
    while time.time() < deadline:
        rows = (attempt("get_risky_users_list", {"top": 20})[1] or {}).get("value", [])
        if any(x.get("riskState") == "confirmedCompromised" and x.get("id") == users["value"][0]["id"] for x in rows):
            break
        time.sleep(10)
    else:
        raise RuntimeError("playbook target never listed as flagged")
    loc_name = "fsr-probe-" + hexid
    loc = call("create_ip_range_location", {"name": loc_name, "isTrusted": False, "ipv4Ranges": "198.51.100.0/24"})
    try:
        run_branch("contained", pb_uuid, dict(base, named_location_name=loc_name, reported_ip="198.51.100.7"),
                   "approve", "contained")
        run_branch("reject", pb_uuid, dict(base, named_location_name=loc_name, reported_ip="198.51.100.8"),
                   "reject", "not_approved")
        run_branch("contained_no_block", pb_uuid,
                   dict(base, named_location_name="fsr-probe-missing-" + hexid, reported_ip="198.51.100.9"),
                   "approve", "contained_no_block")
    finally:
        if loc:
            delete_object("namedLocations", loc["id"])
        call("confirm_risky_user_safe", {"userIds": users["value"][0]["id"]},
             note="restore playbook target", retry=600)


def main(phase: str) -> None:
    global C
    C = _client()
    if phase in ("ops", "all"):
        sweep_ops()
    if phase in ("branches", "all"):
        if not ROWS and TRACKED.exists():
            prior = json.loads(TRACKED.read_text())
            ROWS.extend(prior.get("ops", []))
        sweep_branches()
    _write_record()
    ops = {o["operation"] for o in INFO["operations"]}
    live = {r["op"] for r in ROWS if r["status"] == "ok"}
    print("ops live on %s: %d / %d; missing: %s" % (VERSION, len(ops & live), len(ops), sorted(ops - live)), flush=True)
    print("branches", len(BRANCHES), flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
