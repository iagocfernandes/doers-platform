"""Read-only adapter for the guided release that predates the action broker."""
import time

from backend.connected_read_catalog import ACTIONS
from backend.integration_oauth_permissions import GOOGLE_AUTH, oauth_scopes
from backend.operations import BrokerError

GMAIL_READ_SCOPES = {'https://mail.google.com/', GOOGLE_AUTH + 'gmail.modify', GOOGLE_AUTH + 'gmail.readonly'}
READ_TOOLKITS = {action.toolkit for action in ACTIONS.values()}
NO_ACCESS = frozenset(('integration_not_connected', 'integration_access_denied', 'integration_authorization_required'))


def _authorized_account(store, actor, toolkit):
    if not store.api_key or store._pending(toolkit):
        raise BrokerError('integration_unavailable', 503)
    row = store._row(toolkit)
    if row is None:
        raise BrokerError('integration_not_connected', 409)
    if row['auth_config'] != store._config(toolkit):
        raise BrokerError('integration_unavailable', 503)
    consent = store.db.execute(
        'SELECT actor FROM composio_consent_actors WHERE scope=? AND toolkit=? AND account=?',
        (store.scope_key, toolkit, row['account']),
    ).fetchone()
    if consent is None or consent['actor'] != actor:
        raise BrokerError('integration_access_denied', 403)
    account = store._account(toolkit, row)
    status = account.get('status')
    if (status in ('INITIATED', 'INITIALIZING', 'PENDING', 'INACTIVE', 'EXPIRED', 'REVOKED', 'DISABLED')
            or account.get('is_disabled') is True or account['auth_config'].get('is_disabled') is True):
        raise BrokerError('integration_authorization_required', 409)
    if status != 'ACTIVE':
        raise BrokerError('integration_unavailable', 503)
    if toolkit == 'gmail':
        scopes = oauth_scopes(account)
        if scopes is not None and not scopes & GMAIL_READ_SCOPES:
            raise BrokerError('integration_authorization_required', 409)
    return row['account']


def tools(store, actor):
    if not store.api_key:
        return {'tools': [], 'coverage': 'unavailable'}
    verified, observed, incomplete = set(), 0, False
    with store.budget(2.5), store._locked():
        rows = store.db.execute("""
            SELECT c.toolkit FROM composio_connections AS c
            JOIN composio_consent_actors AS a ON a.scope=c.scope AND a.toolkit=c.toolkit AND a.account=c.account
            WHERE c.scope=? AND a.actor=? ORDER BY c.toolkit
        """, (store.scope_key, actor)).fetchall()
        for row in rows:
            toolkit = row['toolkit']
            if toolkit not in READ_TOOLKITS:
                continue
            if time.monotonic() >= store.request_context.deadline:
                incomplete = True
                break
            try:
                _authorized_account(store, actor, toolkit)
            except BrokerError as exc:
                if exc.code not in NO_ACCESS:
                    incomplete = True
                    continue
            else:
                verified.add(toolkit)
            observed += 1
    return {'tools': [name for name, action in ACTIONS.items() if action.toolkit in verified],
            'coverage': 'confirmed' if not incomplete else 'partial' if observed else 'unavailable'}


def read(store, actor, name, arguments):
    action = ACTIONS.get(name)
    if action is None:
        raise BrokerError('integration_context_unsupported', 403)
    with store.budget(), store._locked():
        account_id = _authorized_account(store, actor, action.toolkit)
        return action.execute(store._http, account_id, store.user_id, arguments)
