#!/usr/bin/env python3
"""Confira o vínculo local do ClickUp ou crie uma sessão MCP privada."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from urllib.parse import unquote
from uuid import UUID

sys.dont_write_bytecode = True
if __package__:
    from .native_whatsapp_migrate import (
        MigrationError, private_dir, read_file, readonly_overlay, sync_dir, write_private,
    )
    from .tenant_profile import _unique_keys, load_profile
    from .verify_native_whatsapp import COMPOSIO_KEY_HEADER, COMPOSIO_SESSION_ID, composio_url_host, read_composio_key
else:
    from native_whatsapp_migrate import (
        MigrationError, private_dir, read_file, readonly_overlay, sync_dir, write_private,
    )
    from tenant_profile import _unique_keys, load_profile
    from verify_native_whatsapp import COMPOSIO_KEY_HEADER, COMPOSIO_SESSION_ID, composio_url_host, read_composio_key


SESSION_ENDPOINT = 'https://backend.composio.dev/api/v3.1/tool_router/session'
RESPONSE_LIMIT = 1024 * 1024
CLICKUP_TOOLS = (
    'CLICKUP_GET_AUTHORIZED_TEAMS_WORKSPACES',
    'CLICKUP_GET_SPACES',
    'CLICKUP_GET_FOLDERS',
    'CLICKUP_GET_FOLDERLESS_LISTS',
    'CLICKUP_GET_LISTS',
    'CLICKUP_GET_FILTERED_TEAM_TASKS',
    'CLICKUP_GET_TASKS',
    'CLICKUP_GET_TASK',
    'CLICKUP_CREATE_TASK',
    'CLICKUP_UPDATE_TASK',
    'CLICKUP_DELETE_TASK',
)
AUTH_CONFIG = re.compile(r'ac_[A-Za-z0-9_-]{1,120}')
ACCOUNT = re.compile(r'ca_[A-Za-z0-9_-]{1,120}')


class SessionError(ValueError):
    pass


def binding_scope(root):
    try:
        binding = json.loads(read_file(root / 'config/integration.json'), object_pairs_hook=_unique_keys)
        organization_id, agent_id = binding['organization_id'], binding['agent_id']
        if any(str(UUID(value)) != value for value in (organization_id, agent_id)):
            raise ValueError()
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        raise SessionError('tenant_binding_invalid') from None
    # This is the profile the tenant integration broker binds to this database.
    return hashlib.sha256(json.dumps((organization_id, agent_id, 'default')).encode()).hexdigest()


def clickup_binding(root):
    expected_scope = binding_scope(root)
    database = root / 'state/integration.composio.sqlite'
    try:
        with readonly_overlay(database) as db:
            scopes = db.execute('''
                SELECT scope FROM composio_connections
                UNION SELECT scope FROM composio_auth_configs LIMIT 2
            ''').fetchall()
            connections = db.execute('''
                SELECT account, auth_config FROM composio_connections
                WHERE scope=? AND toolkit='clickup' LIMIT 2
            ''', (expected_scope,)).fetchall()
            configs = db.execute('''
                SELECT config FROM composio_auth_configs
                WHERE scope=? AND toolkit='clickup' LIMIT 2
            ''', (expected_scope,)).fetchall()
    except (MigrationError, OSError, sqlite3.Error):
        raise SessionError('composio_database_unavailable') from None
    if len(scopes) != 1:
        raise SessionError('composio_scope_not_unique')
    if scopes[0][0] != expected_scope:
        raise SessionError('composio_scope_mismatch')
    if len(connections) != 1 or len(configs) != 1:
        raise SessionError('clickup_binding_incomplete')
    (account, auth_config), = connections
    (config,), = configs
    if (not isinstance(account, str) or not ACCOUNT.fullmatch(account)
            or not isinstance(config, str) or not AUTH_CONFIG.fullmatch(config) or auth_config != config):
        raise SessionError('clickup_binding_invalid')
    return expected_scope, config, account


def rejection_detail(raw):
    # Composio's error message names invalid tool slugs; keep only a short, digit-free summary.
    try:
        error = json.loads(bytes(raw)).get('error') or {}
        message = error.get('message') if isinstance(error, dict) else None
    except (AttributeError, ValueError, RecursionError):
        return ''
    if not isinstance(message, str):
        return ''
    return re.sub(r'[0-9]{6,}|ac_[A-Za-z0-9_-]+|ca_[A-Za-z0-9_-]+', '<oculto>',
                  ''.join(char for char in message if char.isprintable()))[:300]


def create_session(scope_key, auth_config, key, *, transport, account=None):
    try:
        import httpx
    except ImportError:
        raise SessionError('httpx_unavailable') from None

    body = {
        'user_id': 'doers_' + scope_key,
        'toolkits': {'enable': ['clickup']},
        'auth_configs': {'clickup': auth_config},
        **({'connected_accounts': {'clickup': [account]}} if account else {}),
        'tools': {'clickup': {'enable': list(CLICKUP_TOOLS)}},
        'manage_connections': {'enable': False},
        'workbench': {'enable': False},
        'search': {'enable': False},
        'preload': {'tools': 'all'},
    }
    headers = {COMPOSIO_KEY_HEADER: key, 'Accept': 'application/json', 'Accept-Encoding': 'identity'}
    timeout = httpx.Timeout(connect=3, read=3, write=2, pool=1)
    deadline = time.monotonic() + 8
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False, transport=transport) as client:
            with client.stream('POST', SESSION_ENDPOINT, json=body, headers=headers) as response:
                if response.status_code == 408 or response.status_code >= 500:
                    raise SessionError('unknown_session_outcome')
                if response.status_code not in (200, 201):
                    detail = bytearray()
                    for chunk in response.iter_bytes():
                        detail.extend(chunk[:RESPONSE_LIMIT - len(detail)])
                        if len(detail) >= RESPONSE_LIMIT:
                            break
                    summary = rejection_detail(detail)
                    raise SessionError(f'provider_request_rejected:{response.status_code}'
                                       + (f':{summary}' if summary else ''))
                if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                    raise SessionError('provider_response_invalid')
                raw = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise SessionError('unknown_session_outcome')
                    if len(raw) + len(chunk) > RESPONSE_LIMIT:
                        raise SessionError('provider_response_too_large')
                    raw.extend(chunk)
    except httpx.HTTPError:
        # Even a timeout before headers can follow a successful remote create.
        raise SessionError('unknown_session_outcome') from None

    try:
        data = json.loads(raw, object_pairs_hook=_unique_keys)
        # The REST response (201) carries session_id and mcp {type, url}; headers are an SDK-side
        # convenience and may be absent. When present they must be exactly the project key.
        session_id = data['session_id']
        mcp = data['mcp']
        mcp_url = mcp['url']
        if mcp.get('type', 'http') != 'http':
            raise ValueError()
        if not isinstance(session_id, str) or not COMPOSIO_SESSION_ID.fullmatch(session_id):
            raise ValueError()
        composio_url_host(mcp_url)
        if 'headers' in mcp and mcp['headers'] != {COMPOSIO_KEY_HEADER: key}:
            raise ValueError()
        if key in session_id or key in unquote(mcp_url):
            raise ValueError()
    except (KeyError, RecursionError, TypeError, ValueError):
        raise SessionError('provider_response_invalid') from None
    return session_id, mcp_url


def save_session(root, session):
    parent = root / 'private-updates'
    private_dir(parent, create=True, exact=False)
    folder = parent / ('composio-mcp-' + secrets.token_hex(8))
    private_dir(folder, create=True)
    temporary = folder / '.session.tmp'
    destination = folder / 'session.json'
    try:
        write_private(temporary, (json.dumps(session) + '\n').encode())
        os.replace(temporary, destination)
        sync_dir(folder)
        sync_dir(parent)
        sync_dir(root)
    finally:
        temporary.unlink(missing_ok=True)
    return folder.relative_to(root)


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, 'argumentos_invalidos\n')


def utc_now():
    return datetime.now(timezone.utc)


def require_root():
    if os.geteuid() != 0:
        raise SessionError('apply_exige_root')


def main(argv=None, *, transport=None, clock=utc_now):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--apply', action='store_true', help='Cria uma sessão MCP restrita ao ClickUp.')
    args = parser.parse_args(argv)
    try:
        root = load_profile(args.tenant).root
    except (OSError, ValueError):
        parser.exit(2, 'tenant_desconhecido_ou_catalogo_invalido\n')

    try:
        if args.apply:
            require_root()
        scope_key, auth_config, account = clickup_binding(root)
        if not args.apply:
            print(json.dumps({'state': 'local_binding_verified', 'scopes': 1,
                              'clickup_connections': 1, 'clickup_auth_configs': 1}))
            return

        try:
            key = read_composio_key(read_file(root / 'config/runtime.env').decode('utf-8'))
        except (OSError, ValueError):
            raise SessionError('composio_api_key_unavailable') from None
        if not key:
            raise SessionError('composio_api_key_unavailable')
        now = clock()
        if now.utcoffset() is None:
            raise SessionError('session_clock_invalid')
        created_at = now.astimezone(timezone.utc).isoformat()
        session_id, mcp_url = create_session(scope_key, auth_config, key, transport=transport, account=account)
        try:
            folder = save_session(root, dict(session_id=session_id, mcp_url=mcp_url, created_at=created_at))
        except (MigrationError, OSError):
            raise SessionError('session_artifact_write_failed') from None
        print(folder)
    except SessionError as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
