# Field mapping: Microsoft Entra ID v2 → SOAR alerts

What the data-ingestion playbook maps from Entra ID Protection risk detections
(`list_risk_detections`) into the FortiSOAR `alerts` module, what it deliberately
does not map, and where everything else lives. Evidence basis: every alert's stored
`sourcedata` on a live 8.0.1 appliance (28 alerts, 20 distinct keys); the ingestion
spec is `playbooks/ingestion_spec.py`, rendered by
`fsr_playbooks.ingestion_template`.

## Mapped fields

| SOAR field | Vendor source | Notes |
|---|---|---|
| `name` | composed | "Identity risk ({`riskEventType`} | default unknown) on {`userDisplayName` | default `userPrincipalName`}" |
| `sourceId` | `entra-` ~ `id` | natural upsert key with an explicit `entra-` prefix (collision-proof across sources) |
| `source` | connector label | "Microsoft Entra ID v2" |
| `severity` | `riskLevel` | resolveRange picklist map: `low→Low, medium→Medium, high→High, none→Low, unknownFutureValue→Medium`; unmapped → Medium. Live-verified to keep tracking the vendor `riskLevel` even after `riskDetail` flips to confirmedSafe |
| `description` | composed | UPN + `riskState` / `riskLevel` / `activityDateTime` / `lastUpdatedDateTime`: so the vendor lifecycle is visible without opening `sourcedata` |
| `sourcedata` | full detection JSON | the complete vendor payload |
| `state` | (none) | create-only `New` (AlertState); never reset on update |
| `status` | (none) | create-only `Open`. **Vendor `riskState` is deliberately NOT mapped to status**: the confirmedCompromised/confirmedSafe lifecycle drives the connector's own confirm-action playbooks, and the approved design has the analyst (not a re-pull) end the confirmSafe state |
| `type` | (none) | **NOT mapped**: lands on the platform default "Other / Unknown". See decisions |

## Unmapped vendor fields (all preserved in `sourcedata`)

- **Risk detail**: `riskDetail` (the confirm/dismiss action record), `riskState`, `detectionTimingType` (offline seen), `requestId`, `correlationId`, `tokenIssuerType`, `source`
- **User / activity**: `userId`, `userPrincipalName`, `userDisplayName`, `activity`, `ipAddress`, `location`, `activityDateTime`, `detectedDateTime`, `lastUpdatedDateTime`
- **Free-form**: `additionalInfo`

The alerts module on this schema has no columns for these; they ride in
`sourcedata` verbatim. The confirm-action playbooks read `riskState` from
`sourcedata`/fields directly.

## Decisions pending

1. **`type`**: map `riskEventType` → AlertType (live data only shows
   `adminConfirmedUserCompromised` from the confirm-flow seeding; real-world values
   will be `passwordSpray`, `unfamiliarSigninProperties`, `anomalousToken`, ...).
   Small map + Other / Unknown fallback, e.g. passwordSpray → Brute Force Attempts.
2. **`status`**: stays create-only by design (see table): vendor risk lifecycle
   belongs to the confirm-action flow, not to ingestion updates.
