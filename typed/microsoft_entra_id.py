"""Typed input and output models for the microsoft-entra-id-v2 connector (1.0.0).

``OPERATION_MODELS`` maps every registered operation to ``(input, output)``,
the tuple form ``fsr_playbooks.connectors.contract.load_operation_models``
accepts. Input models validate the operation's parameters before any network
call; output models describe the Graph payload. Extra keys are allowed so a
Graph field added later does not break a playbook.

Graph surface (all v1.0): ``/users``, ``/auditLogs/signIns``,
``/auditLogs/directoryAudits``, ``/identityProtection/riskyUsers``,
``/identityProtection/riskDetections``, ``/groups``,
``/identity/conditionalAccess/namedLocations`` and
``/identity/conditionalAccess/policies``.
"""
from __future__ import annotations

import re
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints, field_validator, model_validator

# A Graph entity id (object id, GUID-like), safe to splice into a URL path.
EntityId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_\-]{1,160}$")]
# A user object id or a user principal name. No slash, percent or quote: safe in a path segment.
UserRef = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._@+\-]{1,320}$")]
GraphPath = Annotated[str, StringConstraints(pattern=r"^/(v1\.0|beta)/[A-Za-z0-9_\-/.$=(),'\"%:+ ]*$",
                                              max_length=2000)]
IsoTimestamp = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?Z?$",
                                                  max_length=40)]
_IPV4_CIDR = re.compile(r"^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}/(3[0-2]|[12]?\d)$")
_IPV6_CIDR = re.compile(r"^[0-9A-Fa-f:]{2,39}/(12[0-8]|1[01]\d|[1-9]?\d)$")


class _Out(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


class _In(BaseModel):
    """Input base: blank strings and nulls from the FortiSOAR form mean "not set"."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, coerce_numbers_to_str=True)

    @model_validator(mode="before")
    @classmethod
    def _drop_blanks(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if v not in ("", None)}
        return data


_CHOICE = re.compile(r"\[([^\[\]]+)\]\s*$")


def _strip_choice(value: Any) -> Any:
    """A dynamic dropdown offers "label [id]"; the operation needs the id. A bare id or UPN passes through."""
    if isinstance(value, str):
        match = _CHOICE.search(value)
        return match.group(1).strip() if match else value.strip()
    if isinstance(value, list):
        return [_strip_choice(v) for v in value]
    return value


def _csv_list(value: Any) -> Any:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


# ---------------------------------------------------------------------------
# Shared output shapes
# ---------------------------------------------------------------------------

class User(_Out):
    id: Optional[str] = None
    displayName: Optional[str] = None
    userPrincipalName: Optional[str] = None
    mail: Optional[str] = None
    accountEnabled: Optional[bool] = None
    jobTitle: Optional[str] = None
    department: Optional[str] = None
    createdDateTime: Optional[str] = None


class UsersPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    count: Optional[int] = Field(None, alias="@odata.count")
    value: list[User] = []


class SignIn(_Out):
    id: Optional[str] = None
    createdDateTime: Optional[str] = None
    userDisplayName: Optional[str] = None
    userPrincipalName: Optional[str] = None
    userId: Optional[str] = None
    appDisplayName: Optional[str] = None
    ipAddress: Optional[str] = None
    clientAppUsed: Optional[str] = None
    conditionalAccessStatus: Optional[str] = None
    status: Optional[dict[str, Any]] = None
    location: Optional[dict[str, Any]] = None


class SignInsPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    value: list[SignIn] = []


class DirectoryAudit(_Out):
    id: Optional[str] = None
    activityDateTime: Optional[str] = None
    activityDisplayName: Optional[str] = None
    category: Optional[str] = None
    result: Optional[str] = None
    resultReason: Optional[str] = None
    initiatedBy: Optional[dict[str, Any]] = None
    targetResources: Optional[list[dict[str, Any]]] = None


class DirectoryAuditsPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    value: list[DirectoryAudit] = []


class RiskyUser(_Out):
    id: Optional[str] = None
    userDisplayName: Optional[str] = None
    userPrincipalName: Optional[str] = None
    riskLevel: Optional[str] = None
    riskState: Optional[str] = None
    riskDetail: Optional[str] = None
    riskLastUpdatedDateTime: Optional[str] = None
    isDeleted: Optional[bool] = None
    isProcessing: Optional[bool] = None


class RiskyUsersPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    count: Optional[int] = Field(None, alias="@odata.count")
    value: list[RiskyUser] = []


class RiskDetection(_Out):
    id: Optional[str] = None
    riskEventType: Optional[str] = None
    riskState: Optional[str] = None
    riskLevel: Optional[str] = None
    riskDetail: Optional[str] = None
    detectedDateTime: Optional[str] = None
    userId: Optional[str] = None
    userPrincipalName: Optional[str] = None
    ipAddress: Optional[str] = None
    source: Optional[str] = None
    detectionTimingType: Optional[str] = None


class RiskDetectionsPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    count: Optional[int] = Field(None, alias="@odata.count")
    value: list[RiskDetection] = []


class RiskyUserActionResult(_Out):
    """Result of confirmCompromised, confirmSafe or dismiss (Graph answers 204)."""

    action: str
    user_ids: list[str]
    succeeded: bool


class Group(_Out):
    id: Optional[str] = None
    displayName: Optional[str] = None
    description: Optional[str] = None
    mail: Optional[str] = None
    mailEnabled: Optional[bool] = None
    securityEnabled: Optional[bool] = None
    groupTypes: Optional[list[str]] = None
    createdDateTime: Optional[str] = None


class GroupsPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    count: Optional[int] = Field(None, alias="@odata.count")
    value: list[Group] = []


class DirectoryObjectsPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    value: list[dict[str, Any]] = []


class NamedLocation(_Out):
    id: Optional[str] = None
    displayName: Optional[str] = None
    odataType: Optional[str] = Field(None, alias="@odata.type")
    isTrusted: Optional[bool] = None
    ipRanges: Optional[list[dict[str, Any]]] = None
    createdDateTime: Optional[str] = None
    modifiedDateTime: Optional[str] = None


class NamedLocationsPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    count: Optional[int] = Field(None, alias="@odata.count")
    value: list[NamedLocation] = []


class ConditionalAccessPolicy(_Out):
    id: Optional[str] = None
    displayName: Optional[str] = None
    state: Optional[str] = None
    createdDateTime: Optional[str] = None
    modifiedDateTime: Optional[str] = None
    conditions: Optional[dict[str, Any]] = None
    grantControls: Optional[dict[str, Any]] = None
    sessionControls: Optional[dict[str, Any]] = None


class ConditionalAccessPoliciesPage(_Out):
    context: Optional[str] = Field(None, alias="@odata.context")
    count: Optional[int] = Field(None, alias="@odata.count")
    value: list[ConditionalAccessPolicy] = []


class UserActionResult(_Out):
    """Result of a PATCH on a user (accountEnabled, passwordProfile)."""

    user: str
    succeeded: bool
    accountEnabled: Optional[bool] = None
    forceChangePasswordNextSignIn: Optional[bool] = None
    sessionsRevoked: Optional[bool] = None


class RevokeSessionsResult(_Out):
    """Graph answers revokeSignInSessions with ``{"value": true}``."""

    value: Optional[bool] = None


class GenericResponse(RootModel[Any]):
    """Pass-through for execute_api_request: whatever Graph returned (object, list or True)."""


# ---------------------------------------------------------------------------
# Input models (one per operation)
# ---------------------------------------------------------------------------

class GetUserIn(_In):
    user: UserRef
    select: Optional[str] = Field(None, max_length=1000)

    @field_validator("user", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class ListUsersIn(_In):
    top: Optional[int] = Field(None, ge=1, le=999)
    filter: Optional[str] = Field(None, max_length=2000)
    select: Optional[str] = Field(None, max_length=1000)
    getAllRecords: bool = False
    includeCount: bool = False


class ListSignInsIn(_In):
    user: UserRef
    since: Optional[IsoTimestamp] = None
    top: Optional[int] = Field(None, ge=1, le=999)

    @field_validator("user", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class ListDirectoryAuditsIn(_In):
    since: Optional[IsoTimestamp] = None
    filter: Optional[str] = Field(None, max_length=2000)
    top: Optional[int] = Field(None, ge=1, le=999)
    getAllRecords: bool = False


class ListRiskyUsersIn(_In):
    top: Optional[int] = Field(None, ge=1, le=500)
    filter: Optional[str] = Field(None, max_length=2000)
    getAllRecords: bool = False


class GetRiskyUserIn(_In):
    riskyUserID: EntityId

    @field_validator("riskyUserID", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class ListRiskDetectionsIn(_In):
    # Graph rejects a $top above 500 on risk detections ("Invalid page size specified: '999'.
    # Must be between 1 and 500 inclusive", live-verified), tighter than the shared list default.
    top: Optional[int] = Field(None, ge=1, le=500)
    filter: Optional[str] = Field(None, max_length=2000)
    getAllRecords: bool = False


class RiskyUserIdsIn(_In):
    """Shared input for confirmCompromised, confirmSafe and dismiss."""

    userIds: list[EntityId] = Field(..., min_length=1, max_length=100)

    @field_validator("userIds", mode="before")
    @classmethod
    def _split(cls, value: Any) -> Any:
        return _strip_choice(_csv_list(value))


class DisableEnableUserIn(_In):
    user: UserRef

    @field_validator("user", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class ResetPasswordIn(_In):
    user: UserRef
    revokeSessions: bool = True

    @field_validator("user", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class RevokeSessionsIn(_In):
    user: UserRef

    @field_validator("user", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class GetGroupsIn(_In):
    top: Optional[int] = Field(None, ge=1, le=999)
    filter: Optional[str] = Field(None, max_length=2000)
    getAllRecords: bool = False


class GetGroupMembersIn(_In):
    groupID: EntityId
    top: Optional[int] = Field(None, ge=1, le=999)
    getAllRecords: bool = False

    @field_validator("groupID", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class GetNamedLocationsIn(_In):
    name: Optional[str] = Field(None, max_length=256)
    top: Optional[int] = Field(None, ge=1, le=999)
    includeCount: bool = False


class CreateIpNamedLocationIn(_In):
    name: str = Field(..., min_length=1, max_length=256)
    isTrusted: bool = False
    ipv4Ranges: Optional[list[str]] = Field(None, max_length=200)
    ipv6Ranges: Optional[list[str]] = Field(None, max_length=200)

    @field_validator("ipv4Ranges", "ipv6Ranges", mode="before")
    @classmethod
    def _split(cls, value: Any) -> Any:
        return _csv_list(value)

    @field_validator("ipv4Ranges")
    @classmethod
    def _check_v4(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        for item in value or []:
            if not _IPV4_CIDR.match(item):
                raise ValueError("each IPv4 range must be CIDR, for example 192.0.2.0/24")
        return value

    @field_validator("ipv6Ranges")
    @classmethod
    def _check_v6(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        for item in value or []:
            if not _IPV6_CIDR.match(item):
                raise ValueError("each IPv6 range must be CIDR, for example 2001:db8::/32")
        return value


class ChangeNamedLocationIn(_In):
    """Shared input for block_new_ips and unblock_new_ips."""

    namedLocationID: EntityId
    ipv4Ranges: Optional[list[str]] = Field(None, max_length=200)
    ipv6Ranges: Optional[list[str]] = Field(None, max_length=200)

    @field_validator("ipv4Ranges", "ipv6Ranges", mode="before")
    @classmethod
    def _split(cls, value: Any) -> Any:
        return _csv_list(value)

    @field_validator("ipv4Ranges")
    @classmethod
    def _check_v4(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        for item in value or []:
            if not _IPV4_CIDR.match(item):
                raise ValueError("each IPv4 range must be CIDR, for example 192.0.2.0/24")
        return value

    @field_validator("ipv6Ranges")
    @classmethod
    def _check_v6(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        for item in value or []:
            if not _IPV6_CIDR.match(item):
                raise ValueError("each IPv6 range must be CIDR, for example 2001:db8::/32")
        return value

    @model_validator(mode="after")
    def _need_one(self) -> "ChangeNamedLocationIn":
        if not (self.ipv4Ranges or self.ipv6Ranges):
            raise ValueError("at least one IPv4 or IPv6 range is required")
        return self

    @field_validator("namedLocationID", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class ListConditionalAccessPoliciesIn(_In):
    top: Optional[int] = Field(None, ge=1, le=999)
    filter: Optional[str] = Field(None, max_length=2000)
    getAllRecords: bool = False


class GetConditionalAccessPolicyIn(_In):
    policyID: EntityId

    @field_validator("policyID", mode="before")
    @classmethod
    def _choice(cls, value: Any) -> Any:
        return _strip_choice(value)


class ExecuteApiRequestIn(_In):
    method: Literal["GET", "POST", "PATCH", "PUT", "DELETE"] = "GET"
    endpoint: GraphPath
    params: Optional[dict[str, Any]] = None
    body: Optional[Any] = None


class ChoiceList(RootModel[list[str]]):
    """Dropdown choices: a plain list of strings, as the FortiSOAR step editor expects."""


class NoInput(_In):
    """Dropdown operations take no parameters: the UI calls them with the connector config only."""


# ---------------------------------------------------------------------------
# Op -> (input, output) registry (the contract the framework loads)
# ---------------------------------------------------------------------------

OPERATION_MODELS: dict[str, tuple[type[BaseModel], type[Any]]] = {
    "get_user": (GetUserIn, User),
    "list_users": (ListUsersIn, UsersPage),
    "disable_user": (DisableEnableUserIn, UserActionResult),
    "enable_user": (DisableEnableUserIn, UserActionResult),
    "reset_user_password": (ResetPasswordIn, UserActionResult),
    "revoke_user_sessions": (RevokeSessionsIn, RevokeSessionsResult),
    "list_user_sign_ins": (ListSignInsIn, SignInsPage),
    "list_directory_audits": (ListDirectoryAuditsIn, DirectoryAuditsPage),
    "get_risky_users_list": (ListRiskyUsersIn, RiskyUsersPage),
    "get_risky_user_details": (GetRiskyUserIn, RiskyUser),
    "list_risk_detections": (ListRiskDetectionsIn, RiskDetectionsPage),
    "confirm_risky_user_compromised": (RiskyUserIdsIn, RiskyUserActionResult),
    "confirm_risky_user_safe": (RiskyUserIdsIn, RiskyUserActionResult),
    "dismiss_risky_user": (RiskyUserIdsIn, RiskyUserActionResult),
    "get_groups": (GetGroupsIn, GroupsPage),
    "get_group_users": (GetGroupMembersIn, DirectoryObjectsPage),
    "get_all_named_locations": (GetNamedLocationsIn, NamedLocationsPage),
    "create_ip_range_location": (CreateIpNamedLocationIn, NamedLocation),
    "block_new_ips": (ChangeNamedLocationIn, NamedLocation),
    "unblock_new_ips": (ChangeNamedLocationIn, NamedLocation),
    "list_conditional_access_policies": (ListConditionalAccessPoliciesIn, ConditionalAccessPoliciesPage),
    "get_conditional_access_policy": (GetConditionalAccessPolicyIn, ConditionalAccessPolicy),
    "execute_api_request": (ExecuteApiRequestIn, GenericResponse),
    "list_user_choices": (NoInput, ChoiceList),
    "list_group_choices": (NoInput, ChoiceList),
    "list_named_location_choices": (NoInput, ChoiceList),
    "list_named_location_id_choices": (NoInput, ChoiceList),
    "list_conditional_access_policy_choices": (NoInput, ChoiceList),
    "list_risky_user_choices": (NoInput, ChoiceList),
}

__all__ = ["OPERATION_MODELS"]
