# Release notes

## 1.0.3

Sample playbooks now cover every operation: 19 per-operation playbooks were added beside the existing use-case playbooks. Each one takes its operation's parameters as typed inputs, makes one connector call and returns a summary. Operations whose fields depend on a type are pinned to their first type in the sample. The sample collection is renamed to "Sample - Microsoft Entra ID v2 - 1.0.3".

No connector code changed. Verification: offline tests and compile/validate. The generated per-operation playbooks carry no mock_result, so the mock checks skip them. The three cross-connector close-out steps keep the version they were pinned to (4.0.4); re-pin on the next box build. The new playbooks have not been run against a live box.

## 1.0.2

- A 403 that names missing scopes or roles (a token obtained before a consent change) refreshes the access token once and retries once. A 403 without that reason is not retried.

## 1.0.1

- Dynamic dropdowns: user, risky user, group, named location and conditional access policy pickers are filled from the tenant (apiOperation). Picker values read "label [id]"; the id is taken from the brackets, and a bare id or UPN still works, so existing playbooks keep binding.
- Six hidden dropdown operations back the pickers. They take no parameters and return plain strings.
- Execute Graph API Request shows the Body field only for POST, PATCH and PUT.
- Respond to Compromised User Report: the contained, not_approved and contained_no_block branches are live-proven on the lab box (approve with IP block, reject, and approve with a missing named location).

## 1.0.0

- New connector: Microsoft Entra ID (microsoft-entra-id-v2). Split from microsoft-graph-v2 (5.0.0).
- Users: get, list, disable, enable, reset password (forces change, revokes sessions), revoke sign-in sessions.
- Sign-ins and directory audit logs.
- Identity Protection: risky users (list, get, confirm compromised, confirm safe, dismiss), risk detections.
- Groups and members.
- Named locations: list, create IP range location, block and unblock IP ranges.
- Conditional access policies: list, get.
- Execute Graph API Request for any v1.0 or beta path.
- Every operation validates its parameters before any network call; errors name the field, never the value.
- Paging links must stay on the configured Graph host.
- 401 refreshes the access token once; 429 is retried up to five times, honouring Retry-After.
