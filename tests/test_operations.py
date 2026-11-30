"""Offline behaviour of every operation, over the in-process Graph fake."""
from __future__ import annotations

import pytest

from conftest import ConnectorError
from fake_graph import FakeResponse
from mocks import load_error_fixture, load_mock

USER = "11111111-2222-3333-4444-555555555555"
GROUP = "66666666-7777-8888-9999-000000000000"
RISKY = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
LOC = "0f0f0f0f-1111-2222-3333-444444444444"
POLICY = "99999999-8888-7777-6666-555555555555"


def _calls(fake, method):
    return [c for c in fake.calls if c["method"] == method]


# --- validation happens before any network call ------------------------------

@pytest.mark.parametrize("op,params", [
    ("get_user", {"user": "../groups"}),
    ("get_user", {"user": ""}),
    ("list_users", {"top": 0}),
    ("list_users", {"top": 1000}),
    ("list_user_sign_ins", {"user": "bad user"}),
    ("list_user_sign_ins", {"user": USER, "since": "yesterday"}),
    ("get_risky_user_details", {"riskyUserID": "a/b"}),
    ("confirm_risky_user_compromised", {"userIds": ""}),
    ("confirm_risky_user_safe", {"userIds": "x/../y"}),
    ("get_group_users", {"groupID": "../../me"}),
    ("create_ip_range_location", {"name": "lab", "ipv4Ranges": "192.0.2.0"}),
    ("create_ip_range_location", {"name": "lab", "ipv6Ranges": "not-a-range"}),
    ("create_ip_range_location", {"name": ""}),
    ("block_new_ips", {"namedLocationID": LOC}),
    ("block_new_ips", {"namedLocationID": LOC, "ipv4Ranges": "192.0.2.1"}),
    ("get_conditional_access_policy", {"policyID": "x?y=1"}),
    ("execute_api_request", {"method": "GET", "endpoint": "https://evil.example/v1.0/users"}),
    ("execute_api_request", {"method": "GET", "endpoint": "/v2.0/users"}),
    ("execute_api_request", {"method": "TRACE", "endpoint": "/v1.0/users"}),
])
def test_invalid_input_is_refused_before_any_request(fake, config, connector_info, ops, op, params):
    with pytest.raises(ConnectorError, match="Invalid input"):
        getattr(ops, op)(config, params, connector_info)
    assert fake.calls == [] and fake.token_calls == 0


def test_picker_label_with_id_sends_the_id(fake, config, connector_info, ops):
    ops.get_group_users(config, {"groupID": "Sales team [{0}]".format(GROUP)}, connector_info)
    assert fake.calls[-1]["url"].endswith("/v1.0/groups/" + GROUP + "/members")


def test_bare_upn_still_works_for_playbooks_that_pass_one(fake, config, connector_info, ops):
    ops.disable_user(config, {"user": "alex@contoso.example"}, connector_info)
    assert fake.calls[-1]["url"].endswith("/v1.0/users/alex@contoso.example")


def test_multiselect_picker_values_lose_their_ids(fake, config, connector_info, ops):
    ops.dismiss_risky_user(config, {"userIds": ["Alex [{0}]".format(RISKY), RISKY]}, connector_info)
    assert fake.calls[-1]["json"] == {"userIds": [RISKY, RISKY]}


@pytest.mark.parametrize("op", ["list_user_choices", "list_group_choices", "list_named_location_choices",
                                "list_named_location_id_choices", "list_conditional_access_policy_choices",
                                "list_risky_user_choices"])
def test_dropdown_operations_return_plain_strings(fake, config, connector_info, ops, op):
    out = getattr(ops, op)(config, {}, connector_info)
    assert isinstance(out, list) and all(isinstance(item, str) for item in out)


def test_error_message_names_the_field_not_the_value(fake, config, connector_info, ops):
    with pytest.raises(ConnectorError) as err:
        ops.get_user(config, {"user": "evil/../../x"}, connector_info)
    assert "user" in str(err.value) and "evil" not in str(err.value)


def test_blank_form_values_are_treated_as_unset(fake, config, connector_info, ops):
    ops.list_users(config, {"top": "", "filter": "", "select": "", "getAllRecords": False}, connector_info)
    assert fake.calls[-1]["params"] in (None, {})


def test_numeric_user_is_coerced_to_text(fake, config, connector_info, ops):
    ops.get_user(config, {"user": 1}, connector_info)
    assert fake.calls[-1]["url"].endswith("/v1.0/users/1")


# --- request shapes -----------------------------------------------------------

@pytest.mark.parametrize("op,params,method,suffix", [
    ("get_user", {"user": USER, "select": "id,displayName"}, "GET", "/v1.0/users/" + USER),
    ("list_users", {"top": 5, "filter": "accountEnabled eq false"}, "GET", "/v1.0/users"),
    ("disable_user", {"user": USER}, "PATCH", "/v1.0/users/" + USER),
    ("enable_user", {"user": USER}, "PATCH", "/v1.0/users/" + USER),
    ("revoke_user_sessions", {"user": USER}, "POST", "/v1.0/users/" + USER + "/revokeSignInSessions"),
    ("list_user_sign_ins", {"user": USER, "top": 2}, "GET", "/v1.0/auditLogs/signIns"),
    ("list_directory_audits", {"top": 4}, "GET", "/v1.0/auditLogs/directoryAudits"),
    ("get_risky_users_list", {"top": 4}, "GET", "/v1.0/identityProtection/riskyUsers"),
    ("get_risky_user_details", {"riskyUserID": RISKY}, "GET", "/v1.0/identityProtection/riskyUsers/" + RISKY),
    ("list_risk_detections", {"top": 4}, "GET", "/v1.0/identityProtection/riskDetections"),
    ("confirm_risky_user_compromised", {"userIds": RISKY}, "POST",
     "/v1.0/identityProtection/riskyUsers/confirmCompromised"),
    ("confirm_risky_user_safe", {"userIds": RISKY}, "POST", "/v1.0/identityProtection/riskyUsers/confirmSafe"),
    ("dismiss_risky_user", {"userIds": RISKY}, "POST", "/v1.0/identityProtection/riskyUsers/dismiss"),
    ("get_groups", {"top": 3}, "GET", "/v1.0/groups"),
    ("get_group_users", {"groupID": GROUP}, "GET", "/v1.0/groups/" + GROUP + "/members"),
    ("get_all_named_locations", {"name": "Lab"}, "GET", "/v1.0/identity/conditionalAccess/namedLocations"),
    ("list_conditional_access_policies", {"top": 5}, "GET", "/v1.0/identity/conditionalAccess/policies"),
    ("get_conditional_access_policy", {"policyID": POLICY}, "GET",
     "/v1.0/identity/conditionalAccess/policies/" + POLICY),
])
def test_each_operation_calls_its_graph_endpoint(fake, config, connector_info, ops, op, params, method, suffix):
    getattr(ops, op)(config, params, connector_info)
    call = fake.calls[-1]
    assert call["method"] == method
    assert call["url"].endswith(suffix)


def test_disable_sets_account_enabled_false(fake, config, connector_info, ops):
    out = ops.disable_user(config, {"user": USER}, connector_info)
    assert fake.calls[-1]["json"] == {"accountEnabled": False}
    assert out == {"user": USER, "succeeded": True, "accountEnabled": False}


def test_enable_sets_account_enabled_true(fake, config, connector_info, ops):
    ops.enable_user(config, {"user": USER}, connector_info)
    assert fake.calls[-1]["json"] == {"accountEnabled": True}


def test_reset_password_forces_change_and_revokes_sessions(fake, config, connector_info, ops):
    out = ops.reset_user_password(config, {"user": USER}, connector_info)
    patch, revoke = fake.calls[-2], fake.calls[-1]
    assert patch["json"] == {"passwordProfile": {"forceChangePasswordNextSignIn": True}}
    assert revoke["url"].endswith("/revokeSignInSessions")
    assert out["sessionsRevoked"] is True


def test_reset_password_without_revoke_makes_one_call(fake, config, connector_info, ops):
    out = ops.reset_user_password(config, {"user": USER, "revokeSessions": False}, connector_info)
    assert len(fake.calls) == 1 and out["sessionsRevoked"] is None


def test_risky_user_actions_send_the_id_list(fake, config, connector_info, ops):
    out = ops.confirm_risky_user_compromised(config, {"userIds": "a1, b2"}, connector_info)
    assert fake.calls[-1]["json"] == {"userIds": ["a1", "b2"]}
    assert out == {"action": "confirmCompromised", "user_ids": ["a1", "b2"], "succeeded": True}


def test_sign_in_filter_uses_upn_key_and_since(fake, config, connector_info, ops):
    ops.list_user_sign_ins(config, {"user": "alex@contoso.example", "since": "2026-01-01T00:00:00Z"},
                           connector_info)
    flt = fake.calls[-1]["params"]["$filter"]
    assert "userPrincipalName eq 'alex@contoso.example'" in flt
    assert "createdDateTime ge 2026-01-01T00:00:00Z" in flt


def test_quote_in_user_is_refused_so_no_filter_injection(fake, config, connector_info, ops):
    with pytest.raises(ConnectorError, match="Invalid input"):
        ops.list_user_sign_ins(config, {"user": "x' or userId ne 'y"}, connector_info)
    assert fake.calls == []


def test_sign_in_filter_uses_object_id_key_without_at(fake, config, connector_info, ops):
    ops.list_user_sign_ins(config, {"user": USER}, connector_info)
    assert "userId eq '{0}'".format(USER) in fake.calls[-1]["params"]["$filter"]


def test_directory_audit_filter_combines_since_and_filter(fake, config, connector_info, ops):
    ops.list_directory_audits(config, {"since": "2026-01-01T00:00:00Z",
                                       "filter": "category eq 'UserManagement'"}, connector_info)
    flt = fake.calls[-1]["params"]["$filter"]
    assert "activityDateTime ge 2026-01-01T00:00:00Z" in flt and "category eq 'UserManagement'" in flt


def test_list_users_count_sends_consistency_header(fake, config, connector_info, ops):
    ops.list_users(config, {"includeCount": True, "top": 2}, connector_info)
    assert fake.calls[-1]["headers"].get("ConsistencyLevel") == "eventual"


def test_create_ip_range_location_posts_typed_ranges(fake, config, connector_info, ops):
    ops.create_ip_range_location(config, {"name": "Lab", "ipv4Ranges": "192.0.2.0/24",
                                          "ipv6Ranges": "2001:db8::/32"}, connector_info)
    body = fake.calls[-1]["json"]
    assert body["@odata.type"] == "#microsoft.graph.ipNamedLocation"
    assert body["ipRanges"][0] == {"@odata.type": "#microsoft.graph.iPv4CidrRange", "cidrAddress": "192.0.2.0/24"}
    assert body["ipRanges"][1]["@odata.type"] == "#microsoft.graph.iPv6CidrRange"


# --- block and unblock --------------------------------------------------------

def test_block_adds_new_ranges_and_skips_existing(fake, config, connector_info, ops):
    location = load_mock("create_ip_range_location")
    fake.queue(FakeResponse(200, location))  # GET the location
    ops.block_new_ips(config, {"namedLocationID": LOC, "ipv4Ranges": location["ipRanges"][0]["cidrAddress"]
                               + ",198.51.100.7/32"}, connector_info)
    patch = fake.calls[-1]
    assert patch["method"] == "PATCH"
    cidrs = [r["cidrAddress"] for r in patch["json"]["ipRanges"]]
    assert cidrs.count(location["ipRanges"][0]["cidrAddress"]) == 1
    assert "198.51.100.7/32" in cidrs


def test_unblock_removes_only_the_named_ranges(fake, config, connector_info, ops):
    location = {"displayName": "Lab", "isTrusted": False, "ipRanges": [
        {"@odata.type": "#microsoft.graph.iPv4CidrRange", "cidrAddress": "198.51.100.7/32"},
        {"@odata.type": "#microsoft.graph.iPv4CidrRange", "cidrAddress": "198.51.100.8/32"}]}
    fake.queue(FakeResponse(200, location))
    ops.unblock_new_ips(config, {"namedLocationID": LOC, "ipv4Ranges": "198.51.100.7/32"}, connector_info)
    assert [r["cidrAddress"] for r in fake.calls[-1]["json"]["ipRanges"]] == ["198.51.100.8/32"]


def test_block_refuses_a_trusted_location(fake, config, connector_info, ops):
    fake.queue(FakeResponse(200, {"displayName": "Office", "isTrusted": True, "ipRanges": []}))
    with pytest.raises(ConnectorError, match="trusted"):
        ops.block_new_ips(config, {"namedLocationID": LOC, "ipv4Ranges": "198.51.100.7/32"}, connector_info)
    assert not _calls(fake, "PATCH")


def test_block_refuses_a_non_ip_location(fake, config, connector_info, ops):
    fake.queue(FakeResponse(200, {"displayName": "Countries", "isTrusted": False}))
    with pytest.raises(ConnectorError, match="not an IP range"):
        ops.block_new_ips(config, {"namedLocationID": LOC, "ipv4Ranges": "198.51.100.7/32"}, connector_info)


# --- paging ---------------------------------------------------------------------

def test_get_all_records_follows_nextlinks_and_strips_the_link(fake, config, connector_info, ops):
    out = ops.get_groups(config, {"getAllRecords": True}, connector_info)
    assert len(out["value"]) == 2
    assert "@odata.nextLink" not in out
    assert len([c for c in fake.calls if "skiptoken" in c["url"]]) == 1


def test_paging_link_outside_graph_is_refused(fake, config, connector_info, ops, monkeypatch):
    first = load_mock("get_groups")

    def hostile(self, method, url, **kw):
        fake.calls.append({"method": method, "url": url, "params": None, "json": None, "headers": {}})
        return FakeResponse(200, {**first, "@odata.nextLink": "https://attacker.example/steal"})

    import requests
    monkeypatch.setattr(requests.Session, "request", hostile)
    with pytest.raises(ConnectorError, match="outside the Graph host"):
        ops.get_groups(config, {"getAllRecords": True}, connector_info)
    assert not any("attacker.example" in c["url"] for c in fake.calls)


# --- errors, retries and auth -------------------------------------------------

@pytest.mark.parametrize("key,status", [
    ("graph-404-not-found", 404), ("graph-403-forbidden", 403), ("graph-400-bad-filter", 400),
])
def test_graph_errors_are_raised_with_their_status(fake, config, connector_info, ops, key, status):
    fake.queue_error(key, status)
    fake.queue_error(key, status)  # a 403 naming missing roles is retried once with a fresh token
    with pytest.raises(ConnectorError, match="Status={0} ".format(status)):
        ops.get_user(config, {"user": USER}, connector_info)


def test_403_message_is_the_graph_message(fake, config, connector_info, ops):
    with pytest.raises(ConnectorError, match="does not contain valid permissions"):
        ops.execute_api_request(config, {"method": "GET", "endpoint": "/v1.0/security/secureScores"},
                               connector_info)


def test_401_refreshes_the_token_once(fake, config, connector_info, ops):
    fake.queue_error("graph-401-invalid-token", 401)
    out = ops.get_user(config, {"user": USER}, connector_info)
    assert out["id"]
    assert fake.token_calls >= 2


def test_403_missing_scope_refreshes_the_token_once(fake, config, connector_info, ops):
    # A token obtained before a consent change lacks the new permission: Graph says so with a 403.
    from fake_graph import FakeResponse
    fake.queue(FakeResponse(403, {"error": {"code": "Forbidden", "message": (
        "You cannot perform the requested operation, required scopes are missing in the token.")}}))
    out = ops.get_user(config, {"user": USER}, connector_info)
    assert out["id"]
    assert fake.token_calls >= 2


def test_403_without_a_missing_scope_is_not_retried(fake, config, connector_info, ops):
    from fake_graph import FakeResponse
    fake.queue(FakeResponse(403, {"error": {"code": "Forbidden", "message": "Insufficient privileges to complete the operation."}}))
    with pytest.raises(ConnectorError):
        ops.get_user(config, {"user": USER}, connector_info)
    assert fake.token_calls == 1  # one token for the call; a generic 403 is not retried with a new one


def test_429_is_retried_honouring_retry_after(fake, config, connector_info, ops, no_sleep):
    fake.queue_error("graph-429-throttled", 429, headers={"Retry-After": "7"})
    out = ops.get_user(config, {"user": USER}, connector_info)
    assert out["id"] and no_sleep == [7]


def test_execute_api_request_passes_body_and_query(fake, config, connector_info, ops):
    ops.execute_api_request(config, {"method": "PATCH", "endpoint": "/v1.0/users/" + USER,
                                     "body": '{"accountEnabled": true}', "params": {"$select": "id"}},
                            connector_info)
    assert fake.calls[-1]["json"] == {"accountEnabled": True}
    assert fake.calls[-1]["params"] == {"$select": "id"}


def test_execute_api_request_rejects_non_json_body(fake, config, connector_info, ops):
    with pytest.raises(ConnectorError, match="valid JSON"):
        ops.execute_api_request(config, {"method": "POST", "endpoint": "/v1.0/users", "body": "{nope"},
                                connector_info)


def test_error_fixture_is_the_shape_the_connector_expects():
    assert load_error_fixture("graph-404-not-found")["_status"] == 404
