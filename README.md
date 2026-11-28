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
