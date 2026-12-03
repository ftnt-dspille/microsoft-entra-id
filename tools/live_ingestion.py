#!/usr/bin/env python3
"""Live proof for the Data Ingestion Wizard collection: Entra ID risk detections become FortiSOAR alerts.

Runs the wizard's own ingest path on one box (trigger_ingestion, the Trigger Ingestion Now button) and checks the
outcome against Entra ID itself and against the alerts module:

  C1 first pull       every risk detection updated in the window becomes one alert, keyed on entra- plus its id,
                      and the last-pull-time watermark advances
  C2 re-pull          nothing new: no new alert records, no duplicates, the watermark still advances
  C3 in-place update  a user-level confirm action rewrites the user's latest detection IN PLACE (live-verified:
                      the detection keeps its id, riskState/riskDetail flip, lastUpdatedDateTime moves); the
                      re-pull updates the same FortiSOAR record, the new riskState shows in the description, and
                      the analyst's own alert status is left alone. The mutation direction follows the user's
                      current state so a rerun always changes something; the user always ends confirmSafe, and
                      the restoring action (when one is needed) re-enters the window by design.
  C4 mapping preview  the Data Mapping preview (env_setup) runs Return Sample and writes no alerts and does not
                      move the watermark

Expected detections come from the connector's own list_risk_detections over the same window the playbook reads.
The lab tenant needs at least one risky user with detections (the confirmCompromised seeding recipe; see the
tracker). Nothing is printed except counts, ids, statuses and timestamps. The schedule is never enabled here.

Environment (read at run time, never printed):
  PYFSR_INSTANCE         pyfsr instance alias of the FortiSOAR box (required)
  LIVE_CONFIG/ENTRA_CONFIG  connector configuration name (default "M365 Lab")
  LIVE_INGEST_EVIDENCE   local evidence file (default scratch/ingestion-evidence.json, gitignored)

Flags: --reset (replace the per-configuration ingestion clone first), --c3c4 (run only C3 and C4).
Run through make: make ingestion INSTANCE=<alias> LIVE_ENV=<envrun file>
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONNECTOR = "microsoft-entra-id-v2"
CONFIG_DEFAULT = "M365 Lab"
LABEL = "Microsoft Entra ID v2"
MACRO_STEM = "MicrosoftEntraIDv2LastPullTime_"
OK_RUN = {"Succeeded", "finished"}
BACKFILL_DAYS = 30
MAX_ITEMS = 500  # Graph rejects a $top above 500 on risk detections (live-verified)
WAIT_S = 900
SOURCE_PREFIX = "entra-"
EVIDENCE = Path(os.environ.get("LIVE_INGEST_EVIDENCE") or REPO / "scratch" / "ingestion-evidence.json")
# The confirm actions rewrite the user's risk state through Identity Protection; the user-level flip
# propagates to the detection record within minutes (live-verified on the lab tenant).
STATE_POLL_S = 45
STATE_WAIT_S = 780


def _now_stamp(shift_days: int = 0, shift_seconds: int = 0) -> str:
    t = datetime.now(timezone.utc) + timedelta(days=shift_days, seconds=shift_seconds)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class Harness:
    def __init__(self, client, config: str):
        self.c = client
        self.config = config
        self.version = self.c.connectors.resolve_version(CONNECTOR)
        status = self.c.connectors.ingestion_status(CONNECTOR, config=config, live_schedule=True)
        if not status.configured:
            raise SystemExit("ingestion is not set up for this configuration: run make ingestion-setup first")
        self.status = status
        self.macro = MACRO_STEM + status.playbooks.fetch.uuid.replace("-", "_")
        self.ingest_uuid = status.playbooks.ingest.uuid
        self.results: list[dict] = []
        self.evidence: dict = {"connector": CONNECTOR, "version": self.version, "config": config,
                               "schedule_enabled_before": status.schedule_enabled,
                               "started": _now_stamp(), "checks": [], "runs": []}

    # --- reads ---------------------------------------------------------------------------------
    def entra(self, op: str, **params):
        out = self.c.connectors.execute(CONNECTOR, op, version=self.version, config=self.config, params=params)
        status = str(getattr(out, "status", None) or "Success").lower()
        if status != "success":
            raise SystemExit(f"{op} refused: {getattr(out, 'message', None) or status}")
        return getattr(out, "data", out)

    def detections_since(self, stamp: str) -> dict[str, dict]:
        """sourceId (entra- plus the id) -> detection, for every detection the playbook's window reads."""
        body = self.entra("list_risk_detections", filter=f"lastUpdatedDateTime ge {stamp}", top=MAX_ITEMS)
        return {SOURCE_PREFIX + str(d["id"]): d for d in (body.get("value") or [])}

    def latest_detection_for_user(self, user_id: str) -> dict | None:
        body = self.entra("list_risk_detections", filter=f"userId eq '{user_id}'", top=MAX_ITEMS)
        rows = sorted(body.get("value") or [], key=lambda d: d.get("lastUpdatedDateTime") or "", reverse=True)
        return rows[0] if rows else None

    def risky_user_state(self, user_id: str) -> str | None:
        return self.entra("get_risky_user_details", riskyUserID=user_id).get("riskState")

    def wait_user_state(self, user_id: str, want: str) -> bool:
        deadline = time.time() + STATE_WAIT_S
        while time.time() < deadline:
            if self.risky_user_state(user_id) == want:
                return True
            time.sleep(STATE_POLL_S)
        return False

    def wait_detection_move(self, user_id: str, since: str) -> dict | None:
        """The detection the latest confirm action rewrote: exactly one row should carry a newer timestamp."""
        deadline = time.time() + STATE_WAIT_S
        while time.time() < deadline:
            body = self.entra("list_risk_detections", filter=f"userId eq '{user_id}'", top=MAX_ITEMS)
            moved = [d for d in (body.get("value") or []) if (d.get("lastUpdatedDateTime") or "") > since]
            if moved:
                return max(moved, key=lambda d: d.get("lastUpdatedDateTime") or "")
            time.sleep(STATE_POLL_S)
        return None

    def watermark(self) -> str | None:
        try:
            return self.c.wf_tools.dynamic_variable(self.macro)
        except Exception:  # noqa: BLE001 - a missing variable is the cold-start state
            return None

    def alerts(self) -> list[dict]:
        """Every alert this connector's wizard writes (source = the collection's label)."""
        resp = self.c.get("/api/3/alerts", params={"source": LABEL, "$limit": 1000})
        total = int(resp.get("hydra:totalItems") or 0)
        members = resp.get("hydra:member") or []
        if total > len(members):
            raise SystemExit(f"more than {len(members)} alerts from {LABEL}: raise the page size in the harness")
        return [a for a in members if a.get("source") == LABEL]

    @staticmethod
    def by_source_id(alerts: list[dict]) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for a in alerts:
            out.setdefault(str(a.get("sourceId")), []).append(a)
        return out

    @staticmethod
    def record_id(alert: dict) -> str:
        return alert.get("uuid") or str(alert.get("@id", "")).rsplit("/", 1)[-1]

    # --- writes the checks perform -------------------------------------------------------------
    def trigger_and_wait(self, label: str) -> dict:
        started = time.time()
        task = self.c.connectors.trigger_ingestion(CONNECTOR, config=self.config)
        task_id = task.get("task_id") if isinstance(task, dict) else getattr(task, "task_id", None)
        node = self.c.playbooks.wait_for_task(task_id, timeout=WAIT_S, poll_interval=5)
        rec = {"label": label, "task_id": task_id, "status": getattr(node, "status", None),
               "seconds": round(time.time() - started, 1)}
        self.evidence["runs"].append(rec)
        return rec

    def analyst_status(self) -> str:
        """A non-default AlertStatus value from the box (prefers Investigating), never hard-coded."""
        pick = self.c.picklists.get_picklist("AlertStatus")
        values = [i.get("itemValue") for i in (getattr(pick, "picklists", None) or []) if i.get("itemValue")]
        if "Investigating" in values:
            return "Investigating"
        options = [v for v in values if v != "Open"]
        if not options:
            raise SystemExit(f"no non-default AlertStatus value on the box: {values}")
        return options[0]

    def check(self, name: str, ok: bool, **detail) -> None:
        row = {"check": name, "ok": bool(ok), **detail}
        self.evidence["checks"].append(row)
        print(("PASS " if ok else "FAIL ") + name + " " + json.dumps(detail, default=str, sort_keys=True))

    # --- the checks ----------------------------------------------------------------------------
    def run(self, only_c3c4: bool) -> int:
        self.check_setup()
        if only_c3c4:
            self.check_in_place(self.by_source_id(self.alerts()))
            self.check_preview(self.alerts(), self.watermark())
        else:
            self.check_pulls()
        self.evidence["finished"] = _now_stamp()
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(json.dumps(self.evidence, indent=2, default=str))
        failed = [c["check"] for c in self.evidence["checks"] if not c["ok"]]
        print(f"evidence: {EVIDENCE}")
        return 1 if failed else 0

    def check_setup(self) -> None:
        st = self.c.connectors.ingestion_status(CONNECTOR, config=self.config, live_schedule=True)
        self.check("preflight: schedule is disabled", st.schedule_enabled is False and st.configured,
                   version=self.version, configured=st.configured, schedule_enabled=st.schedule_enabled)

    def check_pulls(self) -> None:
        before = self.alerts()
        base_ids = {str(a["sourceId"]) for a in before if a.get("sourceId")}
        wm0 = self.watermark()
        window1 = wm0 or _now_stamp(shift_days=-BACKFILL_DAYS)
        expected1 = self.detections_since(window1)

        # C1: first pull (or the next one after the watermark)
        r1 = self.trigger_and_wait("pull")
        after1 = self.alerts()
        by1 = self.by_source_id(after1)
        new1 = set(by1) - base_ids
        wm1 = self.watermark()
        dups1 = sum(1 for v in by1.values() if len(v) > 1)
        expected_new = set(expected1) - base_ids
        self.check("C1 pull creates one alert per risk detection in the window",
                   r1["status"] in OK_RUN and bool(expected1) and set(expected1) <= set(by1)
                   and dups1 == 0 and new1 == expected_new and wm1 is not None and (wm0 is None or wm1 > wm0),
                   run=r1["task_id"], run_status=r1["status"], detections_in_window=len(expected1),
                   alerts_before=len(before), alerts_after=len(after1), alerts_new=len(new1),
                   duplicate_source_ids=dups1, watermark_before=wm0, watermark_after=wm1, window_from=window1,
                   note="no risk detection in the window: nothing to prove" if not expected1 else None)

        # C2: re-pull with nothing new
        expected2 = self.detections_since(wm1 or window1)
        n_before2 = len(after1)
        r2 = self.trigger_and_wait("re-pull")
        after2 = self.alerts()
        by2 = self.by_source_id(after2)
        wm2 = self.watermark()
        new2 = len(after2) - n_before2
        expected_new2 = set(expected2) - set(by1)
        self.check("C2 re-pull creates only new risk detections, no duplicates",
                   r2["status"] in OK_RUN and new2 == len(expected_new2)
                   and sum(1 for v in by2.values() if len(v) > 1) == 0
                   and wm2 is not None and (wm1 is None or wm2 > wm1),
                   run=r2["task_id"], run_status=r2["status"], detections_in_window=len(expected2),
                   alerts_before=n_before2, alerts_after=len(after2), alerts_new=new2,
                   expected_new=len(expected_new2), watermark_before=wm1, watermark_after=wm2)

        self.check_in_place(by2)
        # Fresh reads: C3's re-pull legitimately advanced the watermark; a stale baseline
        # here would blame C3's real runs for C4's (non-)movement.
        self.check_preview(self.alerts(), self.watermark())

    def check_in_place(self, by_id: dict[str, list[dict]]) -> None:
        """One user-level confirm action rewrites the user's latest detection in place; the re-pull updates
        the same FortiSOAR record. The mutation direction follows the user's CURRENT state (a confirm action
        on a user already in that state changes nothing), and the user always ends confirmSafe."""
        user = self.evidence.get("seed_user_id")
        if not user:
            raise SystemExit("seed_user_id missing from the evidence: pass ENTRA_SEED_USER_ID")
        state = self.risky_user_state(user)
        mutate_to = "confirmedSafe" if state == "confirmedCompromised" else "confirmedCompromised"
        cleanup_to = "confirmedSafe"
        needs_cleanup = mutate_to != cleanup_to
        self.evidence["c3_user_state_before"] = state
        self.evidence["c3_mutation"] = mutate_to

        # The stamp sits 10s back: Graph writes detection timestamps with microseconds, and a bare-Z
        # second-precision stamp sorts AFTER them in a lexicographic compare.
        stamp = _now_stamp(shift_seconds=-10)
        op = "confirm_risky_user_safe" if mutate_to == "confirmedSafe" else "confirm_risky_user_compromised"
        self.entra(op, userIds=[user])
        moved = self.wait_detection_move(user, stamp)
        if not moved or not self.wait_user_state(user, mutate_to):
            self.check("C3 in-place update", False, reason=f"the {mutate_to} action never reached the "
                       f"detection within {STATE_WAIT_S}s", user_state=self.risky_user_state(user))
            return
        det_id = str(moved.get("id"))
        target = SOURCE_PREFIX + det_id
        record = (by_id.get(target) or [None])[0]
        if record is None:
            self.check("C3 in-place update", False,
                       reason="the confirm action updated a detection that C1 did not ingest (new id?); "
                              "C1/C2 must pass first", detection_id=det_id)
            return
        rec_id = self.record_id(record)
        analyst = self.analyst_status()
        self.c.alerts.update(str(rec_id), {"status": analyst})
        before = self.c.alerts.get(str(rec_id), resolve_picklists=True)
        self.evidence["in_place_target_record"] = str(rec_id)
        try:
            r3 = self.trigger_and_wait("in-place update")
            same = [a for a in self.alerts() if str(a.get("sourceId")) == target]
            cur = self.c.alerts.get(str(rec_id), resolve_picklists=True)
            same_id = bool(same) and self.record_id(same[0]) == rec_id
            want_desc = f"riskState {mutate_to}"
            self.check("C3 in-place update keeps the record and the analyst status",
                       r3["status"] in OK_RUN and len(same) == 1 and same_id
                       and cur.get("status") == analyst and cur.get("state") == before.get("state")
                       and want_desc in (cur.get("description") or ""),
                       run=r3["task_id"], run_status=r3["status"], detection_id=det_id,
                       mutation=mutate_to, matching_alerts=len(same), record_id_same=same_id,
                       analyst_status_before=before.get("status"), analyst_status_after=cur.get("status"),
                       state_before=before.get("state"), state_after=cur.get("state"),
                       risk_state_in_description=want_desc in (cur.get("description") or ""))
        finally:
            if needs_cleanup:
                stamp2 = _now_stamp(shift_seconds=-10)
                self.entra("confirm_risky_user_safe", userIds=[user])
                ok = self.wait_user_state(user, cleanup_to) and bool(self.wait_detection_move(user, stamp2))
                self.check("C3 restore: the user ends confirmSafe (the restoring action itself re-enters "
                           "the window and updates the same record on the next pull)",
                           ok, user_state=self.risky_user_state(user))

    def check_preview(self, alerts_before: list[dict], wm_before: str | None) -> None:
        """Data Mapping preview: the ingest playbook fires with request.env_setup (the wizard's own method)."""
        resp = self.c.post(f"/api/triggers/1/notrigger/{self.ingest_uuid}", data={"request": {"env_setup": True}})
        tid = resp.get("task_id") or (resp.get("task_ids") or [None])[0]
        node = self.c.playbooks.wait(tid, timeout=WAIT_S, interval=5)
        tree = self.c.playbooks.run_tree(tid)
        status = getattr(node, "status", None) or getattr(tree, "status", None)
        self.evidence["runs"].append({"label": "mapping preview (env_setup)", "task_id": tid, "status": status})
        steps = {}
        try:
            steps = self.c.playbooks.run_env(str(tree.pk)).steps
        except Exception:  # noqa: BLE001 - step results need debug logging; the step names still come back
            steps = {}
        raw = steps["Return Sample"].result if steps.get("Return Sample") else None
        sample = raw.get("sample") if isinstance(raw, dict) else None
        after = self.alerts()
        wm_after = self.watermark()
        create_status = steps["Create Record"].status if steps.get("Create Record") else "not run"
        sample_ok = isinstance(sample, dict) and bool(sample.get("title") or sample.get("id"))
        self.check("C4 mapping preview returns a sample, skips Create Record, moves nothing",
                   status in OK_RUN and sample_ok and create_status in ("not run", "skipped")
                   and len(after) == len(alerts_before) and wm_after == wm_before,
                   run=tid, run_status=status, sample_returned=sample_ok, create_record_step=create_status,
                   alerts_before=len(alerts_before), alerts_after=len(after),
                   watermark_before=wm_before, watermark_after=wm_after, steps_seen=sorted(steps))


def reset_setup(client, config: str) -> dict:
    """Replace the per-configuration ingestion clone with one built from the installed sample, schedule disabled."""
    removed = client.connectors.remove_ingestion(CONNECTOR, config=config)
    made = client.connectors.ensure_ingestion(CONNECTOR, config=config, cron="*/15 * * * *", enabled=False)
    return {"removed": str(removed)[:200], "existed_after": getattr(made, "existed", None)}


def main() -> int:
    alias = os.environ.get("PYFSR_INSTANCE", "")
    if not alias:
        print("set PYFSR_INSTANCE to the box alias", file=sys.stderr)
        return 2
    from pyfsr.instances import InstanceRegistry

    config = os.environ.get("LIVE_CONFIG") or os.environ.get("ENTRA_CONFIG") or CONFIG_DEFAULT
    client = InstanceRegistry.load().client(alias)  # one client for this process
    client.timeout = 300  # the reset path deletes/rebuilds a collection; 30s times out under load
    setup = reset_setup(client, config) if "--reset" in sys.argv else None
    harness = Harness(client, config)
    seed_user = os.environ.get("ENTRA_SEED_USER_ID", "")
    if not seed_user:
        seed_file = REPO / "scratch" / "seed.json"
        if seed_file.is_file():
            seed_user = (json.loads(seed_file.read_text()).get("scratch_b_id") or "")
    if not seed_user:
        sys.exit("no seed user: pass ENTRA_SEED_USER_ID or keep scratch/seed.json from make seed")
    harness.evidence["seed_user_id"] = seed_user
    if setup:
        harness.evidence["reset"] = setup
        print("reset", setup, flush=True)
    return harness.run(only_c3c4="--c3c4" in sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
