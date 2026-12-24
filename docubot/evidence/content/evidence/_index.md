---
title: "Microsoft Entra ID v2: evidence"
weight: 1
---

The Entra ID connector ingests Identity Protection risk events. The Data
Ingestion page lists no row for this connector, so the configuration and the
run are the ingest-side evidence.

The connector's Configurations tab with the lab configuration selected.

<!-- step: ev01-01-configuration -->
![entra-01-configuration](entra-01-configuration.png?height=600px)

One Entra ID Protection risk event as a FortiSOAR alert, with the mapped
type and the source ID keeping its `entra-` prefix.

The Respond to Compromised User Report run, FINISHED, from the executed logs.

<!-- step: ev01-04-usecase-run -->
![entra-04-usecase-run](entra-04-usecase-run.png?height=600px)

The OUTPUT pane of the List Risky Users step, the live risky-user list the
connector read. The Analyst Gate declined containment in this run, so no
session revoke is shown.

<!-- step: ev01-05-step-output -->
![entra-05-step-output](entra-05-step-output.png?height=600px)

The ingested alert, with its mapped type, status and source ID.

<!-- step: ev01-03-ingested-alert -->
![entra-03-ingested-alert](entra-03-ingested-alert.png?height=600px)
