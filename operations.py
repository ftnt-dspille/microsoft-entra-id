import json
from time import sleep

from pydantic import ValidationError
from requests import exceptions as req_exceptions

from connectors.core.connector import ConnectorError, get_logger

from .constant import (
    CA_POLICIES,
    DEFAULT_RETRY_AFTER,
    DIRECTORY_AUDITS,
    GROUPS,
    IP_NAMED_LOCATION,
    IPV4_RANGE,
    IPV6_RANGE,
    MAX_RETRY_AFTER,
    MAX_THROTTLE_RETRIES,
    NAMED_LOCATIONS,
    RISK_DETECTIONS,
    RISKY_USERS,
    SIGN_INS,
    USERS,
)
from .microsoft_api_auth import MicrosoftAuth, check
from .typed.microsoft_entra_id import (
    ChangeNamedLocationIn,
    CreateIpNamedLocationIn,
    DisableEnableUserIn,
    ExecuteApiRequestIn,
    GetConditionalAccessPolicyIn,
    GetGroupMembersIn,
    GetGroupsIn,
    GetNamedLocationsIn,
    GetRiskyUserIn,
    GetUserIn,
    ListConditionalAccessPoliciesIn,
    ListDirectoryAuditsIn,
    ListRiskDetectionsIn,
    ListRiskyUsersIn,
    ListSignInsIn,
    ListUsersIn,
    NoInput,
    ResetPasswordIn,
    RevokeSessionsIn,
    RiskyUserIdsIn,
)

logger = get_logger('microsoft-entra-id-v2')

MAX_PAGES = 500
REQUEST_TIMEOUT = 120


def _parse(model, params):
    """Validate an operation's parameters before any network call.

    Only the field location and the rule are reported, never the submitted value.
    """
    try:
        return model.model_validate(params or {})
    except ValidationError as err:
        problems = ['{0}: {1}'.format('.'.join(str(p) for p in e['loc']) or 'input', e['msg'])
                    for e in err.errors()]
        raise ConnectorError('Invalid input: ' + '; '.join(problems))


def _graph_error(response):
    try:
        graph_error = response.json().get('error', {})
        message = graph_error.get('message') or response.reason
        code = graph_error.get('code') or 'Unknown'
    except ValueError:
        message, code = response.reason, 'NonJSONResponse'
    return 'Microsoft Graph Error | Status={0} | Code={1} | Message={2}'.format(
        response.status_code, code, message)


def _retry_after(response):
    try:
        seconds = int(response.headers.get('Retry-After', DEFAULT_RETRY_AFTER))
    except (TypeError, ValueError):
        seconds = DEFAULT_RETRY_AFTER
    return min(max(seconds, 1), MAX_RETRY_AFTER)


_MISSING_SCOPE_MARKERS = ('required scopes are missing', 'does not contain valid permissions', 'required roles are missing')


def _names_missing_scopes(response):
    """True for a 403 that says the token lacks a scope or role (a token obtained before a consent change)."""
    if response.status_code != 403:
        return False
    text = (response.text or '').lower()
    return any(marker in text for marker in _MISSING_SCOPE_MARKERS)


def graph_request(method, path, config, connector_info, params=None, body=None, absolute=False):
    """One Graph call with the connector's auth.

    - 401, or a 403 naming missing scopes/roles: the cached token is dropped and the call is retried once
      with a fresh one (a token obtained before a consent change lacks the new permission until it expires).
    - 429: retried up to MAX_THROTTLE_RETRIES times, honouring Retry-After.
    - Absolute URLs (paging links) must stay on the configured Graph host, so the
      bearer token never leaves for another host.
    """
    ms = MicrosoftAuth(config)
    url = path if absolute else ms.host + path
    if absolute and not url.startswith(ms.host + '/'):
        raise ConnectorError('Refusing to follow a paging link outside the Graph host')
    refreshed = False
    throttled = 0
    while True:
        session = ms.get_session(config, connector_info)
        headers = {}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        if params and '$count' in params:
            headers['ConsistencyLevel'] = 'eventual'
        try:
            response = session.request(method, url, params=None if absolute else params,
                                       json=body, headers=headers, verify=ms.verify_ssl,
                                       timeout=REQUEST_TIMEOUT)
        except req_exceptions.SSLError:
            raise ConnectorError('An SSL error occurred')
        except req_exceptions.ConnectionError:
            raise ConnectorError('A connection error occurred')
        except req_exceptions.Timeout:
            raise ConnectorError('The request timed out')
        except req_exceptions.RequestException:
            raise ConnectorError('There was an error while handling the request')

        if (response.status_code == 401 or _names_missing_scopes(response)) and not refreshed:
            refreshed = True
            config.pop('accessToken', None)
            logger.info('Graph answered %s; refreshing the access token once', response.status_code)
            continue
        if response.status_code == 429 and throttled < MAX_THROTTLE_RETRIES:
            throttled += 1
            delay = _retry_after(response)
            logger.warning('Graph throttled the request (429); retry %s in %s s', throttled, delay)
            sleep(delay)
            continue
        if response.status_code in (200, 201, 202, 204):
            return response.json() if response.content else True
        message = _graph_error(response)
        logger.error(message)
        raise ConnectorError(message)


def _collect_pages(first, config, connector_info):
    """Follow @odata.nextLink to the end and merge the ``value`` arrays."""
    result = dict(first)
    result['value'] = list(first.get('value', []))
    link = first.get('@odata.nextLink')
    seen = set()
    pages = 1
    while link:
        if link in seen or pages >= MAX_PAGES:
            raise ConnectorError('Paging stopped: a link repeated or the page limit was reached')
        seen.add(link)
        page = graph_request('GET', link, config, connector_info, absolute=True)
        pages += 1
        result['value'].extend(page.get('value', []))
        link = page.get('@odata.nextLink')
    result.pop('@odata.nextLink', None)
    return result


def _clean(payload):
    return {k: v for k, v in payload.items() if v not in (None, '', [])}


def _quote(value):
    """Escape a value for an OData string literal."""
    return str(value).replace("'", "''")


def _and(*clauses):
    parts = [c for c in clauses if c]
    return ' and '.join('({0})'.format(p) for p in parts) if parts else None


def _list_get(config, connector_info, path, inp, extra=None):
    """A collection GET with paging, top and an optional filter."""
    query = _clean(dict(extra or {}, **{
        '$top': 999 if inp.getAllRecords else inp.top,
        '$filter': inp.filter,
    }))
    response = graph_request('GET', path, config, connector_info, params=query or None)
    if inp.getAllRecords:
        return _collect_pages(response, config, connector_info)
    return response


def _ip_ranges(ipv4, ipv6):
    ranges = [{'@odata.type': IPV4_RANGE, 'cidrAddress': cidr} for cidr in (ipv4 or [])]
    ranges += [{'@odata.type': IPV6_RANGE, 'cidrAddress': cidr} for cidr in (ipv6 or [])]
    return ranges


# --- users ------------------------------------------------------------------

def get_user(config, params, connector_info):
    inp = _parse(GetUserIn, params)
    query = _clean({'$select': inp.select})
    return graph_request('GET', '{0}/{1}'.format(USERS, inp.user), config, connector_info,
                         params=query or None)


def list_users(config, params, connector_info):
    inp = _parse(ListUsersIn, params)
    query = _clean({
        '$top': 999 if inp.getAllRecords else inp.top,
        '$filter': inp.filter,
        '$select': inp.select,
        '$count': 'true' if inp.includeCount else None,
    })
    response = graph_request('GET', USERS, config, connector_info, params=query or None)
    if inp.getAllRecords:
        return _collect_pages(response, config, connector_info)
    return response


def _set_account_enabled(config, connector_info, inp, enabled):
    graph_request('PATCH', '{0}/{1}'.format(USERS, inp.user), config, connector_info,
                  body={'accountEnabled': enabled})
    return {'user': inp.user, 'succeeded': True, 'accountEnabled': enabled}


def disable_user(config, params, connector_info):
    return _set_account_enabled(config, connector_info, _parse(DisableEnableUserIn, params), False)


def enable_user(config, params, connector_info):
    return _set_account_enabled(config, connector_info, _parse(DisableEnableUserIn, params), True)


def reset_user_password(config, params, connector_info):
    """Force a password change at next sign-in and, by default, revoke sessions.

    No password is generated, sent or returned: Graph accepts a passwordProfile
    with only ``forceChangePasswordNextSignIn`` set, so the user must complete
    a reset before signing in again.
    """
    inp = _parse(ResetPasswordIn, params)
    path = '{0}/{1}'.format(USERS, inp.user)
    graph_request('PATCH', path, config, connector_info,
                  body={'passwordProfile': {'forceChangePasswordNextSignIn': True}})
    out = {'user': inp.user, 'succeeded': True, 'forceChangePasswordNextSignIn': True,
           'sessionsRevoked': None}
    if inp.revokeSessions:
        revoked = graph_request('POST', path + '/revokeSignInSessions', config, connector_info)
        out['sessionsRevoked'] = bool(revoked.get('value')) if isinstance(revoked, dict) else True
    return out


def revoke_user_sessions(config, params, connector_info):
    inp = _parse(RevokeSessionsIn, params)
    response = graph_request('POST', '{0}/{1}/revokeSignInSessions'.format(USERS, inp.user), config,
                             connector_info)
    return response if isinstance(response, dict) else {'value': bool(response)}


# --- sign-ins and audit logs ------------------------------------------------

def list_user_sign_ins(config, params, connector_info):
    inp = _parse(ListSignInsIn, params)
    key = 'userPrincipalName' if '@' in inp.user else 'userId'
    query = {
        '$filter': _and("{0} eq '{1}'".format(key, _quote(inp.user)),
                        "createdDateTime ge {0}".format(inp.since) if inp.since else None),
        '$top': inp.top or 50,
    }
    return graph_request('GET', SIGN_INS, config, connector_info, params=query)


def list_directory_audits(config, params, connector_info):
    inp = _parse(ListDirectoryAuditsIn, params)
    query = _clean({
        '$filter': _and("activityDateTime ge {0}".format(inp.since) if inp.since else None, inp.filter),
        '$top': 999 if inp.getAllRecords else (inp.top or 50),
    })
    response = graph_request('GET', DIRECTORY_AUDITS, config, connector_info, params=query or None)
    if inp.getAllRecords:
        return _collect_pages(response, config, connector_info)
    return response


# --- identity protection ----------------------------------------------------

def get_risky_users_list(config, params, connector_info):
    inp = _parse(ListRiskyUsersIn, params)
    return _list_get(config, connector_info, RISKY_USERS, inp)


def get_risky_user_details(config, params, connector_info):
    inp = _parse(GetRiskyUserIn, params)
    return graph_request('GET', '{0}/{1}'.format(RISKY_USERS, inp.riskyUserID), config, connector_info)


def list_risk_detections(config, params, connector_info):
    inp = _parse(ListRiskDetectionsIn, params)
    return _list_get(config, connector_info, RISK_DETECTIONS, inp)


def _risky_user_action(config, params, connector_info, action):
    inp = _parse(RiskyUserIdsIn, params)
    graph_request('POST', '{0}/{1}'.format(RISKY_USERS, action), config, connector_info,
                  body={'userIds': inp.userIds})
    return {'action': action, 'user_ids': inp.userIds, 'succeeded': True}


def confirm_risky_user_compromised(config, params, connector_info):
    return _risky_user_action(config, params, connector_info, 'confirmCompromised')


def confirm_risky_user_safe(config, params, connector_info):
    return _risky_user_action(config, params, connector_info, 'confirmSafe')


def dismiss_risky_user(config, params, connector_info):
    return _risky_user_action(config, params, connector_info, 'dismiss')


# --- groups -----------------------------------------------------------------

def get_groups(config, params, connector_info):
    inp = _parse(GetGroupsIn, params)
    return _list_get(config, connector_info, GROUPS, inp)


def get_group_users(config, params, connector_info):
    inp = _parse(GetGroupMembersIn, params)
    path = '{0}/{1}/members'.format(GROUPS, inp.groupID)
    query = _clean({'$top': 999 if inp.getAllRecords else inp.top})
    response = graph_request('GET', path, config, connector_info, params=query or None)
    if inp.getAllRecords:
        return _collect_pages(response, config, connector_info)
    return response


# --- named locations and conditional access ---------------------------------

def get_all_named_locations(config, params, connector_info):
    inp = _parse(GetNamedLocationsIn, params)
    query = _clean({
        '$top': inp.top,
        '$filter': "displayName eq '{0}'".format(_quote(inp.name)) if inp.name else None,
        '$count': 'true' if inp.includeCount else None,
    })
    return graph_request('GET', NAMED_LOCATIONS, config, connector_info, params=query or None)


def create_ip_range_location(config, params, connector_info):
    inp = _parse(CreateIpNamedLocationIn, params)
    body = {
        '@odata.type': IP_NAMED_LOCATION,
        'displayName': inp.name,
        'isTrusted': inp.isTrusted,
        'ipRanges': _ip_ranges(inp.ipv4Ranges, inp.ipv6Ranges),
    }
    return graph_request('POST', NAMED_LOCATIONS, config, connector_info, body=body)


def _change_ip_ranges(config, params, connector_info, block):
    inp = _parse(ChangeNamedLocationIn, params)
    path = '{0}/{1}'.format(NAMED_LOCATIONS, inp.namedLocationID)
    location = graph_request('GET', path, config, connector_info)
    if 'ipRanges' not in location:
        raise ConnectorError('The named location is not an IP range location.')
    if location.get('isTrusted'):
        raise ConnectorError('The named location is trusted; it cannot be used to block or unblock addresses.')
    wanted = set(inp.ipv4Ranges or []) | set(inp.ipv6Ranges or [])
    ranges = list(location['ipRanges'])
    if block:
        present = {r.get('cidrAddress') for r in ranges}
        ranges += [r for r in _ip_ranges(inp.ipv4Ranges, inp.ipv6Ranges)
                   if r['cidrAddress'] not in present]
    else:
        ranges = [r for r in ranges if r.get('cidrAddress') not in wanted]
    body = {'@odata.type': IP_NAMED_LOCATION, 'ipRanges': ranges}
    updated = graph_request('PATCH', path, config, connector_info, body=body)
    if isinstance(updated, dict):
        return updated
    return {'id': inp.namedLocationID, 'displayName': location.get('displayName'),
            'isTrusted': False, 'ipRanges': ranges}


def block_new_ips(config, params, connector_info):
    return _change_ip_ranges(config, params, connector_info, block=True)


def unblock_new_ips(config, params, connector_info):
    return _change_ip_ranges(config, params, connector_info, block=False)


def list_conditional_access_policies(config, params, connector_info):
    inp = _parse(ListConditionalAccessPoliciesIn, params)
    return _list_get(config, connector_info, CA_POLICIES, inp)


def get_conditional_access_policy(config, params, connector_info):
    inp = _parse(GetConditionalAccessPolicyIn, params)
    return graph_request('GET', '{0}/{1}'.format(CA_POLICIES, inp.policyID), config, connector_info)


# --- dynamic dropdown choices -----------------------------------------------
# The step editor calls these (apiOperation) to fill a picker. They return plain
# strings: "label [id]" where the id is what the operation needs; the typed
# input models strip the "[id]" back out, so a bare id or UPN still works.

CHOICE_TOP = 100


def _choices(config, connector_info, path, query, label_key, with_id=True):
    _parse(NoInput, {})
    query = dict(query, **{'$top': CHOICE_TOP})
    rows = graph_request('GET', path, config, connector_info, params=query).get('value', [])
    seen, out = set(), []
    for row in rows:
        text = row.get(label_key)
        if not text:
            continue
        choice = '{0} [{1}]'.format(text, row.get('id')) if with_id else text
        if choice not in seen:
            seen.add(choice)
            out.append(choice)
    return out


def list_user_choices(config, params, connector_info):
    return _choices(config, connector_info, USERS,
                    {'$select': 'id,userPrincipalName', '$filter': 'accountEnabled eq true'},
                    'userPrincipalName')


def list_group_choices(config, params, connector_info):
    return _choices(config, connector_info, GROUPS, {'$select': 'id,displayName'}, 'displayName')


def list_named_location_choices(config, params, connector_info):
    return _choices(config, connector_info, NAMED_LOCATIONS, {}, 'displayName', with_id=False)


def list_named_location_id_choices(config, params, connector_info):
    return _choices(config, connector_info, NAMED_LOCATIONS, {}, 'displayName', with_id=True)


def list_conditional_access_policy_choices(config, params, connector_info):
    return _choices(config, connector_info, CA_POLICIES, {'$select': 'id,displayName'}, 'displayName')


def list_risky_user_choices(config, params, connector_info):
    return _choices(config, connector_info, RISKY_USERS, {'$select': 'id,userPrincipalName'},
                    'userPrincipalName')


# --- generic ----------------------------------------------------------------

def execute_api_request(config, params, connector_info):
    inp = _parse(ExecuteApiRequestIn, params)
    body = inp.body
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            raise ConnectorError('Body must be valid JSON')
    return graph_request(inp.method, inp.endpoint, config, connector_info,
                         params=inp.params or None, body=body)


def _check_health(config, connector_info):
    if check(config, connector_info):
        list_users(config, {'top': 1}, connector_info)
        return True
    return False


operations = {
    'get_user': get_user,
    'list_users': list_users,
    'disable_user': disable_user,
    'enable_user': enable_user,
    'reset_user_password': reset_user_password,
    'revoke_user_sessions': revoke_user_sessions,
    'list_user_sign_ins': list_user_sign_ins,
    'list_directory_audits': list_directory_audits,
    'get_risky_users_list': get_risky_users_list,
    'get_risky_user_details': get_risky_user_details,
    'list_risk_detections': list_risk_detections,
    'confirm_risky_user_compromised': confirm_risky_user_compromised,
    'confirm_risky_user_safe': confirm_risky_user_safe,
    'dismiss_risky_user': dismiss_risky_user,
    'get_groups': get_groups,
    'get_group_users': get_group_users,
    'get_all_named_locations': get_all_named_locations,
    'create_ip_range_location': create_ip_range_location,
    'block_new_ips': block_new_ips,
    'unblock_new_ips': unblock_new_ips,
    'list_conditional_access_policies': list_conditional_access_policies,
    'get_conditional_access_policy': get_conditional_access_policy,
    'execute_api_request': execute_api_request,
    'list_user_choices': list_user_choices,
    'list_group_choices': list_group_choices,
    'list_named_location_choices': list_named_location_choices,
    'list_named_location_id_choices': list_named_location_id_choices,
    'list_conditional_access_policy_choices': list_conditional_access_policy_choices,
    'list_risky_user_choices': list_risky_user_choices,
}
