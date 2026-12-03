#!/usr/bin/env python3
"""Generate playbooks/ingestion.yaml: the Data Ingestion Wizard collection for Microsoft Entra ID v2.

Built from fsr_playbooks.ingestion_template (the framework's three-playbook chain: Init Macros,
Fetch, Ingest). Fully declarative: fetch_connector / fetch_operation make the template emit the
connector's real ``list_risk_detections`` Fetch step; fetch_params carries its arguments; no
post-processing.

The use case: Identity Protection risk detections become FortiSOAR alerts, one per detection.
A risk detection is the security event behind a compromised-user response: the
"Respond to Compromised User Report" playbook closes the loop, and confirmCompromised /
confirmSafe (proven live on the lab tenant) rewrites riskDetail on the user's detections and
moves their lastUpdatedDateTime, so an admin action re-enters the window and the alert
refreshes in place.

* Fetch reads detections updated since the watermark (lastUpdatedDateTime), up to
  Maximum Records Per Run (the op's top, max 500 -- Graph rejects a higher page size
  on risk detections). Cold start reads the backfill window.
* Create Record upserts an alert per detection, keyed on sourceId = the detection id.
  State and status are create-only, so an analyst's triage in FortiSOAR is never reset by a
  later pull; riskState and the full detection payload ride in sourcedata, and the description
  carries riskState / riskLevel / the timestamps.
* severity maps the vendor riskLevel; "none" reads as Low (an admin-resolved detection is
  still an event worth having in the trail).

Regenerate with the framework's interpreter (it owns the template and the ``yaml`` dumper):

    PYTHONPATH=<framework checkout>:<pyfsr src> \\
        ~/PycharmProjects/fsr-playbook-framework/.venv/bin/python playbooks/ingestion_spec.py

Then run ``python3 playbooks/build.py --instance <box-alias>`` to compile both YAML sources
into playbooks.json (the compile checks the connector step against the box's catalog).
"""
from __future__ import annotations

import json
import pathlib
import sys

import yaml
from fsr_playbooks.ingestion_template import IngestionSpec, _Dumper, ingestion_template

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "ingestion.yaml"
INFO = ROOT / "info.json"

CONNECTOR = "microsoft-entra-id-v2"
LABEL = "Microsoft Entra ID v2"

# Synthetic record: the Data Mapping preview and the offline mock both read it. Reserved domains
# and invented ids only; no nulls or booleans (Jinja would render them wrong inside the preview).
SAMPLE_DETECTION = {
    "id": "0000000000000000000000000000000000000000000000000000000000000000",
    "requestId": "",
    "correlationId": "",
    "riskEventType": "unfamiliarFeatures",
    "riskState": "atRisk",
    "riskLevel": "medium",
    "riskDetail": "none",
    "source": "IdentityProtection",
    "detectionTimingType": "realtime",
    "activity": "signin",
    "tokenIssuerType": "AzureAD",
    "ipAddress": "203.0.113.10",
    "activityDateTime": "2026-01-01T00:00:00.0000000Z",
    "detectedDateTime": "2026-01-01T00:00:00.0000000Z",
    "lastUpdatedDateTime": "2026-01-01T00:00:00.0000000Z",
    "userId": "00000000-0000-0000-0000-000000000000",
    "userDisplayName": "Sample User (preview)",
    "userPrincipalName": "sample@example.invalid",
    "additionalInfo": '[{"Key":"mitreTechniques","Value":"T1078"}]',
}

FETCH_COMMENT = (
    "Identity Protection detections updated since the watermark. list_risk_detections filters on "
    "lastUpdatedDateTime, so a re-read window returns changed detections too: a user-level "
    "confirmCompromised or confirmSafe rewrites the user's latest detection IN PLACE -- the "
    "detection keeps its id, riskState and riskDetail flip, and lastUpdatedDateTime moves "
    "(live-verified on the lab tenant) -- so the alert refreshes in place. Older detections of "
    "the same user keep their historical state. Create Record upserts on the detection id. State "
    "and status are create-only, so an analyst's triage in FortiSOAR is never reset by a later "
    "pull. The window has no upper bound: the watermark is the lagged clock read before the "
    "fetch, so nothing updated after it is skipped."
)


def build_spec(version: str) -> IngestionSpec:
    return IngestionSpec(
        slug=CONNECTOR,
        label=LABEL,
        module="alerts",
        source_id_field="id",
        records_path="value",
        name_template=(
            "Identity risk ({{ vars.item.riskEventType | default('unknown') }}) on "
            "{{ vars.item.userDisplayName | default(vars.item.userPrincipalName, true) }}"
        ),
        description_template=(
            "Identity Protection detection on {{ vars.item.userPrincipalName }}: riskState "
            "{{ vars.item.riskState }}, riskLevel {{ vars.item.riskLevel }}, detected "
            "{{ vars.item.activityDateTime }}, last updated {{ vars.item.lastUpdatedDateTime }}."
        ),
        severity_field="riskLevel",
        severity_map={"low": "Low", "medium": "Medium", "high": "High", "none": "Low",
                      "unknownFutureValue": "Medium"},
        default_severity="Medium",
        # The entra- prefix keeps this connector's records distinct from every other M365
        # connector's records (FortiSOAR alerts.sourceId is unique across sources).
        source_id_prefix="entra-",
        # riskEventType names the detection; mapped values route onto AlertType items and
        # everything else (adminConfirmedUserCompromised, unfamiliarSigninProperties, ...)
        # lands on the platform default (Other / Unknown). Status stays create-only: the
        # vendor riskState lifecycle belongs to the confirm-action playbooks, not to updates.
        type_field="riskEventType",
        type_map={"passwordspray": "Brute Force Attempts", "malwareinfectedip": "Malware"},
        sample_record=SAMPLE_DETECTION,
        backfill_days=30,
        max_items=500,
        lag_seconds=120,
        version=version,
        collection=f"Sample - {LABEL} Ingestion - {version}",
        fetch_connector=CONNECTOR,
        fetch_operation="list_risk_detections",
        fetch_params={
            "filter": "lastUpdatedDateTime ge {{ vars.window_from }}",
            "top": "{{ vars.max_items }}",
            "getAllRecords": False,
        },
        fetch_comment=FETCH_COMMENT,
    )


def render() -> str:
    """The ingestion collection as YAML text (what ingestion.yaml holds)."""
    version = json.loads(INFO.read_text())["version"]
    doc = ingestion_template(build_spec(version))
    header = (
        f"# Data ingestion playbooks for {LABEL} ({CONNECTOR}).\n"
        "# Generated by playbooks/ingestion_spec.py from fsr_playbooks.ingestion_template\n"
        "# (fetch_connector / fetch_operation / fetch_params on the spec; no post-processing).\n"
        "# Fetch is the connector's list_risk_detections operation, windowed on lastUpdatedDateTime;\n"
        "# Create Record upserts alerts on entra- plus the detection id.\n\n"
    )
    return header + yaml.dump(doc, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


def main() -> int:
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
