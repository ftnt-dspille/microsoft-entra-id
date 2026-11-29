#!/usr/bin/env python3
"""Run live.yaml through the shared harness, with a state hook before each risky-user branch.

The harness runs a branch's `before` operations and then the playbook, with no wait on the result. Graph's
Identity Protection can take minutes to show a flagged user in the risky-user list the playbook reads, so a
fixed wait is not reliable. This wrapper sets the scratch user's state before each risky-user branch and polls
get_risky_users_list until the state is visible (15 minutes at most). It changes nothing in pyfsr: it wraps
`pyfsr.connector_live.run_branch`, which `main` looks up at call time.

    python tools/run_live.py --instance <alias>        (make live passes it through envrun)

The scratch user comes from scratch/seed.json. A timed-out hook restores the user to confirmSafe before it fails.
"""
from __future__ import annotations

import sys
import time
from typing import Any

from pyfsr import connector_live as cl

CONNECTOR = "microsoft-entra-id-v2"
WAIT_SECONDS = 900
POLL_SECONDS = 20
RISKY = ("atRisk", "confirmedCompromised")

# Branch name -> the state the playbook needs before it starts.
HOOKS = {
    "no_action": "safe",
    "contained": "compromised",
    "contained_no_block": "compromised",
    "reject": "compromised",
}


def _execute(run: cl.Run, op: str, params: dict[str, Any]) -> Any:
    out = run.client.connectors.execute(run.connector, op, version=run.version, config=run.config, params=params)
    status = getattr(out, "status", None)
    if str(status or "Success").lower() != "success":
        raise RuntimeError("%s returned %s" % (op, status))
    return getattr(out, "data", out) or {}


def _user_state(run: cl.Run) -> str | None:
    uid = run.seed["scratch_b_id"]
    rows = _execute(run, "get_risky_users_list", {"top": 10}).get("value", [])
    for row in rows:
        if row.get("id") == uid:
            return row.get("riskState")
    return None


def _visible(state: str | None, want: str) -> bool:
    if want == "compromised":
        return state in RISKY
    return state not in RISKY


def _set_state(run: cl.Run, want: str) -> None:
    op = "confirm_risky_user_compromised" if want == "compromised" else "confirm_risky_user_safe"
    _execute(run, op, {"userIds": run.seed["scratch_b_id"]})


def _wait_for(run: cl.Run, want: str) -> None:
    deadline = time.time() + WAIT_SECONDS
    while True:
        if _visible(_user_state(run), want):
            return
        if time.time() > deadline:
            _set_state(run, "safe")  # never leave the scratch user flagged after a failed wait
            raise RuntimeError("the scratch user's %s state did not show within %d s" % (want, WAIT_SECONDS))
        time.sleep(POLL_SECONDS)


_original_run_branch = cl.run_branch


def run_branch(run: cl.Run, spec: dict[str, Any]) -> dict[str, Any]:
    want = HOOKS.get(spec.get("name", ""))
    if want is not None:
        _set_state(run, want)
        _wait_for(run, want)
    return _original_run_branch(run, spec)


cl.run_branch = run_branch


if __name__ == "__main__":
    sys.exit(cl.main(sys.argv[1:]))
