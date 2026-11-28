""" Copyright start
  Copyright (C) 2008 - 2024 Fortinet Inc.
  All rights reserved.
  FORTINET CONFIDENTIAL & FORTINET PROPRIETARY SOURCE CODE
  Copyright end """

STATUS = {
    'Active': 'active',
    'InProgress': 'inProgress',
    'Resolved': 'resolved'
}

GRAPH_SCOPE = "https://graph.microsoft.com/.default offline_access"
GRAPH_RESOURCE = "https://graph.microsoft.com"
GRAPH_API_VERSION = "v1.0"
AUTH_BEHALF_OF_USER = "On behalf of User - Delegated Permission"
AUTH_USING_APP = "Without a User - Application Permission"
DEFAULT_REDIRECT_URL = "https://localhost/myapp"
CLIENT_CREDENTIALS = "client_credentials"
AUTHORIZATION_CODE = "authorization_code"
REFRESH_TOKEN = "refresh_token"
LOGIN_HOST = "https://login.microsoftonline.com"

USERS = "/v1.0/users"
GROUPS = "/v1.0/groups"
SIGN_INS = "/v1.0/auditLogs/signIns"
DIRECTORY_AUDITS = "/v1.0/auditLogs/directoryAudits"
RISKY_USERS = "/v1.0/identityProtection/riskyUsers"
RISK_DETECTIONS = "/v1.0/identityProtection/riskDetections"
NAMED_LOCATIONS = "/v1.0/identity/conditionalAccess/namedLocations"
CA_POLICIES = "/v1.0/identity/conditionalAccess/policies"

IPV4_RANGE = "#microsoft.graph.iPv4CidrRange"
IPV6_RANGE = "#microsoft.graph.iPv6CidrRange"
IP_NAMED_LOCATION = "#microsoft.graph.ipNamedLocation"

MAX_RETRY_AFTER = 120
MAX_THROTTLE_RETRIES = 5
DEFAULT_RETRY_AFTER = 10
