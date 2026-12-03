# microsoft-entra-id-v2

FortiSOAR connector for Microsoft Entra ID (Azure AD) through Microsoft Graph v1.0.

Operations: users (get, list, enable, disable, reset password, revoke sign-in sessions), sign-in logs,
directory audit logs, Identity Protection (risky users, risk detections, confirm compromised / safe, dismiss),
groups and members, named locations (list, create IP range, block and unblock IP ranges), conditional access
policies (list, get), a generic Graph request, and six hidden dropdown operations that feed the picker fields.

Authentication: application permissions with a client secret (the same app registration as the other
microsoft-*-v2 connectors). Scopes per operation are listed in each operation's description in info.json.

Layout: `operations.py` (operations), `typed/microsoft_entra_id.py` (pydantic models per operation, the
source of the parameter list), `scripts/gen_info.py` (regenerates info.json from the models),
`mocks/` (sanitised live captures and error envelopes), `tools/capture_entra_id.py` (live capture driver),
`playbooks/` (sample playbook, built with `playbooks/build.py --instance <box>`), `tests/` (offline suite).

Regenerate and test:

    python scripts/gen_info.py          # after changing the models
    python -m pytest                    # offline; no network
    python playbooks/build.py --instance <box-alias>

## Data Ingestion Wizard (scheduled)

`ingestion_supported` is true, with the `scheduled` mode. The collection "Sample - Microsoft Entra ID v2
Ingestion - 1.0.2" (in `playbooks/playbooks.json`, generated into `playbooks/ingestion.yaml`) pulls Identity
Protection risk detections and writes each one as a FortiSOAR alert:

- **Fetch** runs `list_risk_detections` with the OData filter `lastUpdatedDateTime ge <watermark>` and `top`
  equal to Maximum Records Per Run (default 500; Graph rejects a higher page size on risk detections).
- **Create Record** upserts on `sourceId`, which is `entra-` followed by the detection id (the prefix keeps the
  record apart from every other M365 connector's records; FortiSOAR's `alerts.sourceId` is unique). Name is
  "Identity risk (<riskEventType>) on <user>"; severity maps the vendor riskLevel (none/low to Low, medium to
  Medium, high to High); the description carries riskState, riskLevel and the detection timestamps.
- `status` and `state` are create-only, so triage in FortiSOAR is not reset by a later pull.
- The watermark moves only after Create Record. A window that reaches Maximum Records Per Run (500) fails the run
  rather than advance past detections it did not read.
- A user-level confirm action (Confirm Risky User Compromised / Confirm Risky User Safe) rewrites the user's
  LATEST detection in place -- the detection keeps its id, riskState and riskDetail flip, and
  lastUpdatedDateTime moves (live-verified on the lab tenant) -- so the alert refreshes in place. Older
  detections keep their historical state.
- The schedule is created disabled (`tools/ingestion_setup.py`). Enable it in the Data Ingestion screen.

Regenerate and rebuild:

- `make ingestion-spec FSR_FW_SRC=<fsr-playbook-framework checkout> PYFSR_SRC=<pyfsr src>` regenerates
  `playbooks/ingestion.yaml` from `fsr_playbooks.ingestion_template`.
- `python3 playbooks/build.py --instance <box-alias>` compiles both YAML sources into `playbooks/playbooks.json`;
  push it to the box with `fsrpb push --instance <box-alias> playbooks/playbooks.json` (or compile and push the
  ingestion YAML alone when the use-case collection is already current).

Live proof (`make ingestion INSTANCE=<alias> LIVE_ENV=<envrun file>`, optional `LIVE_FLAGS=--reset` or `--c3c4`)
runs the wizard's own ingest on a box and checks C1 first pull, C2 re-pull, C3 in-place update (a user-level
confirm action; the mutation direction follows the user's current state and the user always ends confirmSafe,
analyst status kept) and C4 mapping preview. It needs a risky user with detections in the tenant (step 6 of the
setup below). Evidence goes to `scratch/ingestion-evidence.json` (gitignored).

## Setting up a test environment

1. Tenant and licences. Entra ID P1 covers sign-in and directory audit logs and conditional access. Risky
   users and risk detections need Entra ID P2 (or the Identity Protection add-on). The lab used a Microsoft
   365 E5 trial, and the Identity Protection licence was assigned to each test user. The risky-user API
   answered only after that per-user assignment.
2. Create two or three test users (`user@example.com` style UPNs in your env file) with a usage location set.
3. Entra ID > App registrations > New registration (single tenant). Use an app for this connector alone if you
   want a narrow audit trail. Certificates & secrets > New client secret.
4. API permissions > Microsoft Graph > Application permissions, then Grant admin consent:
   - `User.Read.All` to read users; `User.ReadWrite.All` for enable, disable and password reset.
   - `User.RevokeSessions.All` for revoke sign-in sessions.
   - `AuditLog.Read.All` for sign-in logs and directory audits.
   - `IdentityRiskyUser.Read.All`, `IdentityRiskyUser.ReadWrite.All` (confirm and dismiss) and
     `IdentityRiskEvent.Read.All` (risk detections).
   - `Policy.Read.All` for conditional access policies; `Policy.ReadWrite.ConditionalAccess` for named
     locations (IP ranges, block and unblock).
   - Group operations need `Group.Read.All`, or `Group.ReadWrite.All` for membership changes. This was not
     separately checked against the group operations, so confirm it with a 403 test.
5. Configure the connector with Tenant ID, Client ID, Client Secret, Verify SSL on, and run Health Check.
6. Seed risk state. Confirm a test user compromised with the connector's Confirm Risky User Compromised
   operation (Graph returns 204 and sets the risk level to high), then confirm safe or dismiss it to reset.
   Risk detections come from real risky sign-ins, which a lab cannot script, so those operations have only
   the captured responses. The first risky state can take hours to appear after the assignment.
7. Revoke sessions uses `POST /users/{id}/revokeSignInSessions` with a JSON body. In the lab Graph answered
   405 to the older `revokeSessions` name, so do not use that name.
8. Offline tests: `python3 -m venv .venv`, `uv pip install --python .venv/bin/python -r requirements-dev.txt`,
   then `.venv/bin/python -m pytest -q`. The suite uses a loopback Graph fake.
9. Live runs: `tools/capture_entra_id.py` captures fixtures through the installed connector, and
   `tools/live_sweep.py` runs every operation and branch. `docs/live-record.json` records the sanitised
   results: 29 of 29 operations on 1.0.1. The Respond playbook (approval through Teams, then block the user or
   not) has four branches recorded; the contained, not-approved and contained-without-block branches have no run.
10. Known limits. Risk detections are not controllable in a lab. The risky state reverts before a sweep in
   some runs, which is why the contained branches did not record.

If the framework pin in `requirements-dev.txt` cannot be fetched from git (the pinned `fsrpb` line failed in our check), install the other requirements, then the framework package from a local checkout: `uv pip install --python .venv/bin/python <framework-checkout>/packaging/fsr_playbooks`.
### Make targets

- `make test`: offline suite with the coverage gate (`COV_MIN`, default 80). No tenant call.
- `make seed INSTANCE=<alias> ENTRA_SCRATCH_PREFIX_B=<first name> ENTRA_PROTECTED_PREFIXES=<prefixes>`
  (with `LIVE_ENV=<envrun file>` for the app credentials): resolves the scratch user, one alert and a named
  location into `scratch/seed.json` (gitignored). The protected list must include `bob`, and the seed refuses
  any user whose UPN starts with a protected prefix. Use a comma-separated list such as `bob,<admin>`.
- `make live INSTANCE=<alias> LIVE_ENV=<envrun file>`: runs `live.yaml`: read ops, expected refusals, risky-user
  operations on the scratch user, and the three approval branches of the Respond playbook (contained, contained
  without the IP block, not approved) plus the no-action branch. Each branch has an `expect_step`, so a run that
  takes the wrong path fails. The scratch user's Identity Protection state is restored after each branch.
  Probe objects that are created and deleted per run stay in `tools/live_sweep.py`, which `live.yaml` lists as
  not live-testable.

