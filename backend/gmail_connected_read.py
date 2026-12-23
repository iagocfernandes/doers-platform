"""Authorize each Gmail search against a profile connection and its consenting actor."""
import re

from backend.connected_read_catalog import ACTIONS
from backend.operations import BrokerError

GOOGLE_AUTH = 'https://www.googleapis.com/auth/'

GMAIL_READ_SCOPES = {'https://mail.google.com/', GOOGLE_AUTH + 'gmail.modify', GOOGLE_AUTH + 'gmail.readonly'}


def oauth_scopes(account):
    """Read bounded scope evidence from an identity-checked OAuth account."""
    config, state = account['auth_config'], account.get('state')
    if (not isinstance(state, dict) or state.get('authScheme') != 'OAUTH2' or
            config.get('auth_scheme', 'OAUTH2') != 'OAUTH2' or account.get('authScheme', 'OAUTH2') != 'OAUTH2' or
            account.get('is_disabled', False) is not False or config.get('is_disabled', False) is not False):
        return None
    value = state.get('val')
    if not isinstance(value, dict) or value.get('status', 'ACTIVE') != 'ACTIVE':
        return None
    scope = value.get('scope')
    if not isinstance(scope, str) or not 0 < len(scope) <= 4096 or not scope.isascii() or not scope.isprintable():
        return None
    # OAuth commonly uses spaces, while some providers return comma-separated scopes.
    tokens = re.split(r'[ ,]+', scope.strip(' ,'))
    if tokens == [''] or len(tokens) > 128:
        return None
    return set(tokens)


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


def read(store, actor, name, arguments):
    action = ACTIONS.get(name)
    if action is None:
        raise BrokerError('integration_context_unsupported', 403)
    with store.budget(), store._locked():
        account_id = _authorized_account(store, actor, action.toolkit)
        return action.execute(store._reader(), account_id, store.user_id, arguments)
