from contextlib import closing, nullcontext, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest
from unittest.mock import patch

import httpx

if __package__:
    from . import composio_mcp_session as session, tenant_profile
else:
    import composio_mcp_session as session
    import tenant_profile


ORG = '11111111-1111-4111-8111-111111111111'
AGENT = '22222222-2222-4222-8222-222222222222'
SCOPE = hashlib.sha256(json.dumps((ORG, AGENT, 'default')).encode()).hexdigest()
USER_ID = 'doers_' + SCOPE
CLICKUP_ACCOUNT = 'ca_private_clickup_fixture'
CLICKUP_CONFIG = 'ac_private_clickup_fixture'
KEY = 'PRIVATE_KEY_fixture_value_0123456789'
MCP_URL = 'https://mcp.composio.dev/mcp/session-private-fixture'
SESSION_ID = 'trs_private_session_fixture'
NOW = datetime(2026, 12, 9, 17, 15, 30, tzinfo=timezone.utc)


class ComposioSessionTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        tenants_root = Path(workspace).resolve()
        self.root = tenants_root / 'gustavo'
        (self.root / 'state').mkdir(parents=True)
        (self.root / 'config').mkdir()
        self.db_path = self.root / 'state/integration.composio.sqlite'
        self.runtime_env = self.root / 'config/runtime.env'
        self.runtime_env.write_text(f'DOERS_COMPOSIO_API_KEY={KEY}\n')
        (self.root / 'config/integration.json').write_text(json.dumps({'organization_id': ORG, 'agent_id': AGENT}))
        self.enterContext(patch.object(tenant_profile, 'TENANTS_ROOT', tenants_root))
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
                CREATE TABLE composio_connections (
                    scope TEXT NOT NULL, toolkit TEXT NOT NULL, account TEXT NOT NULL,
                    auth_config TEXT NOT NULL, link TEXT, expires TEXT, PRIMARY KEY(scope,toolkit));
                CREATE TABLE composio_auth_configs (
                    scope TEXT NOT NULL, toolkit TEXT NOT NULL, config TEXT NOT NULL,
                    scheme TEXT NOT NULL, PRIMARY KEY(scope,toolkit));
            ''')
            db.executemany('INSERT INTO composio_connections VALUES (?, ?, ?, ?, NULL, NULL)', [
                (SCOPE, 'clickup', CLICKUP_ACCOUNT, CLICKUP_CONFIG),
                (SCOPE, 'gmail', 'ca_private_gmail_fixture', 'ac_private_gmail_fixture'),
            ])
            db.executemany('INSERT INTO composio_auth_configs VALUES (?, ?, ?, ?)', [
                (SCOPE, 'clickup', CLICKUP_CONFIG, 'OAUTH2'),
                (SCOPE, 'gmail', 'ac_private_gmail_fixture', 'OAUTH2'),
            ])
        self.requests = []
        # Shape documented for POST /api/v3.1/tool_router/session (201): no mcp.headers.
        self.payload = {'session_id': SESSION_ID, 'mcp': {'type': 'http', 'url': MCP_URL},
                        'tool_router_tools': [], 'config': {}, 'config_version': 1, 'ignored_field': KEY}
        self.upstream = lambda: httpx.Response(201, json=self.payload)

    def tree(self):
        return {str(path.relative_to(self.root)): path.read_bytes() if path.is_file() else None
                for path in self.root.rglob('*')}

    def transport(self, request):
        self.requests.append(request)
        return self.upstream()

    def cli(self, *options, tenant='gustavo', exit_code=None, simulate_root=True):
        stdout, stderr = io.StringIO(), io.StringIO()
        # The filesystem helpers still check ownership against the test user's uid.
        root_check = patch.object(session, 'require_root') if simulate_root else nullcontext()
        with redirect_stdout(stdout), redirect_stderr(stderr), root_check:
            args = ['--tenant', tenant, *options]
            transport = httpx.MockTransport(self.transport)
            if exit_code is None:
                session.main(args, transport=transport, clock=lambda: NOW)
            else:
                with self.assertRaises(SystemExit) as cm:
                    session.main(args, transport=transport, clock=lambda: NOW)
                self.assertEqual(cm.exception.code, exit_code)
        for private in (KEY, MCP_URL, SESSION_ID, SCOPE, USER_ID, CLICKUP_ACCOUNT, CLICKUP_CONFIG, ORG, AGENT):
            self.assertNotIn(private, stdout.getvalue() + stderr.getvalue())
        return stdout.getvalue(), stderr.getvalue()

    def test_observation_never_loads_key_posts_or_creates_wal_sidecars(self):
        self.runtime_env.unlink()
        before = self.tree()
        self.assertNotIn('state/integration.composio.sqlite-wal', before)
        with patch.object(session, 'read_composio_key', side_effect=AssertionError('observed key')):
            out, err = self.cli()
        self.assertEqual(json.loads(out), {'state': 'local_binding_verified', 'scopes': 1,
                                           'clickup_connections': 1, 'clickup_auth_configs': 1})
        self.assertEqual(err, '')
        self.assertEqual(self.requests, [])
        self.assertEqual(self.tree(), before)

    def test_observation_uses_committed_rows_in_active_wal(self):
        with closing(sqlite3.connect(self.db_path)) as writer:
            writer.execute('PRAGMA wal_autocheckpoint=0')
            # The other scope exists exclusively in the WAL, not the checkpointed DB.
            writer.execute('INSERT INTO composio_auth_configs VALUES (?, ?, ?, ?)',
                           ('b' * 64, 'googledrive', 'ac_fixture_other', 'OAUTH2'))
            writer.commit()
            before = self.tree()
            self.assertGreater(len(before['state/integration.composio.sqlite-wal']), 0)
            self.assertEqual(self.cli(exit_code=1), ('', 'composio_scope_not_unique\n'))
            after = self.tree()
            self.assertEqual(before.keys(), after.keys())
            for path in before.keys() - {'state/integration.composio.sqlite-shm'}:
                self.assertEqual(before[path], after[path])
            self.assertEqual(self.requests, [])

    def test_incomplete_wal_refused_without_recreating_sidecars(self):
        wal = self.db_path.with_name(self.db_path.name + '-wal')
        wal.touch()
        before = self.tree()
        self.assertEqual(self.cli(exit_code=1), ('', 'composio_database_unavailable\n'))
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.requests, [])

    def test_clickup_scope_must_match_exact_tenant_binding_and_profile(self):
        for scope in ((ORG, AGENT, 'secondary'), (AGENT, ORG, 'default')):
            with self.subTest(scope=scope), closing(sqlite3.connect(self.db_path)) as writer:
                foreign = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
                writer.execute('UPDATE composio_auth_configs SET scope=?', (foreign,))
                writer.execute('UPDATE composio_connections SET scope=?', (foreign,))
                writer.commit()
                self.assertEqual(self.cli('--apply', exit_code=1), ('', 'composio_scope_mismatch\n'))
                self.assertEqual(self.requests, [])

    def test_missing_or_different_clickup_auth_config_refused_before_post(self):
        with closing(sqlite3.connect(self.db_path)) as writer:
            writer.execute("DELETE FROM composio_auth_configs WHERE toolkit='clickup'")
            writer.commit()
            self.assertEqual(self.cli('--apply', exit_code=1), ('', 'clickup_binding_incomplete\n'))
            writer.execute('INSERT INTO composio_auth_configs VALUES (?, ?, ?, ?)',
                           (SCOPE, 'clickup', 'ac_fixture_mismatch', 'OAUTH2'))
            writer.commit()
            self.assertEqual(self.cli('--apply', exit_code=1), ('', 'clickup_binding_invalid\n'))
        self.assertEqual(self.requests, [])

    def test_unknown_tenant_apply_without_root_and_environment_key_refused(self):
        with patch.object(session, 'clickup_binding', side_effect=AssertionError('accessed tenant')):
            result = self.cli('--apply', tenant='unknown-slug', exit_code=2)
        self.assertEqual(result, ('', 'tenant_desconhecido_ou_catalogo_invalido\n'))
        with patch('os.geteuid', return_value=1000):
            self.assertEqual(self.cli('--apply', exit_code=1, simulate_root=False), ('', 'apply_exige_root\n'))
        self.runtime_env.unlink()
        with patch.dict(os.environ, {'DOERS_COMPOSIO_API_KEY': KEY}):
            self.assertEqual(self.cli('--apply', exit_code=1), ('', 'composio_api_key_unavailable\n'))
        self.assertEqual(self.requests, [])

    def test_apply_posts_exact_clickup_scope_and_writes_only_private_artifact(self):
        before = self.tree()
        with patch.dict(os.environ, {'DOERS_COMPOSIO_API_KEY': 'IGNORED_ENVIRONMENT_FIXTURE',
                                     'HTTPS_PROXY': 'https://invalid-proxy.example'}):
            out, err = self.cli('--apply')
        self.assertEqual(err, '')
        relative = out.strip()
        self.assertRegex(relative, r'^private-updates/composio-mcp-[a-f0-9]{16}$')
        folder = self.root / relative
        artifact = folder / 'session.json'
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(artifact.stat().st_mode), 0o600)
        self.assertEqual(folder.stat().st_uid, os.geteuid())
        self.assertEqual(artifact.stat().st_uid, os.geteuid())
        raw = artifact.read_bytes()
        self.assertEqual(json.loads(raw), {'session_id': SESSION_ID, 'mcp_url': MCP_URL,
                                          'created_at': NOW.isoformat()})
        self.assertNotIn(KEY.encode(), raw)
        after = self.tree()
        self.assertEqual(after.keys() - before.keys(), {'private-updates', relative, relative + '/session.json'})
        self.assertEqual({path: after[path] for path in before}, before)
        request, = self.requests
        self.assertEqual(request.method, 'POST')
        self.assertEqual(str(request.url), 'https://backend.composio.dev/api/v3.1/tool_router/session')
        self.assertEqual(request.headers['x-api-key'], KEY)
        body = json.loads(request.content)
        tools = {'clickup': {'enable': list(session.CLICKUP_TOOLS)}}
        self.assertEqual(body, {'user_id': USER_ID, 'toolkits': {'enable': ['clickup']},
                                'auth_configs': {'clickup': CLICKUP_CONFIG},
                                'connected_accounts': {'clickup': [CLICKUP_ACCOUNT]}, 'tools': tools,
                                'manage_connections': {'enable': False}, 'workbench': {'enable': False},
                                'search': {'enable': False}, 'preload': {'tools': 'all'}})
        self.assertTrue({'CLICKUP_GET_FILTERED_TEAM_TASKS', 'CLICKUP_CREATE_TASK', 'CLICKUP_DELETE_TASK'}
                        <= set(tools['clickup']['enable']))

    def test_rejects_untrusted_response_without_writing(self):
        invalid_values = (
            ('url', 'https://evil-composio.dev/mcp'),
            ('url', 'http://backend.composio.dev/mcp'),
            ('url', 'https://user@backend.composio.dev/mcp'),
            ('url', MCP_URL + '#fragment'),
            ('url', MCP_URL + '?' + 'a' * 2048),
            ('url', MCP_URL + '?credential=' + KEY),
            ('url', MCP_URL + '/%50' + KEY[1:]),
            ('headers', {'x-api-key': KEY, 'authorization': KEY}),
            ('headers', {'x-api-key': 'WRONG_KEY_FIXTURE'}),
            ('type', 'sse'),
        )
        before = self.tree()
        for field, value in invalid_values:
            with self.subTest(field=field, value=value):
                self.payload['mcp'] = {'type': 'http', 'url': MCP_URL, field: value}
                self.requests.clear()
                self.assertEqual(self.cli('--apply', exit_code=1), ('', 'provider_response_invalid\n'))
                self.assertEqual(self.tree(), before)
                self.assertEqual(len(self.requests), 1)
        for payload in ({'session_id': 'trs_' + KEY, 'mcp': {'type': 'http', 'url': MCP_URL}},
                        {'id': SESSION_ID, 'mcp': {'type': 'http', 'url': MCP_URL}}):
            self.payload = payload
            self.assertEqual(self.cli('--apply', exit_code=1), ('', 'provider_response_invalid\n'))
            self.assertEqual(self.tree(), before)

    def test_accepts_sdk_style_headers_equal_to_project_key(self):
        self.payload['mcp']['headers'] = {'x-api-key': KEY}
        stdout, stderr = self.cli('--apply')
        self.assertEqual(stderr, '')
        self.assertNotIn(KEY, stdout)

    def test_rejection_names_invalid_slug_without_private_values(self):
        message = f'Invalid tool slug CLICKUP_NOPE for {CLICKUP_CONFIG} {CLICKUP_ACCOUNT} 5521999999999'
        self.upstream = lambda: httpx.Response(400, json={'error': {'message': message}})
        before = self.tree()
        stdout, stderr = self.cli('--apply', exit_code=1)
        self.assertTrue(stderr.startswith('provider_request_rejected:400:Invalid tool slug CLICKUP_NOPE'))
        for private in (KEY, CLICKUP_CONFIG, CLICKUP_ACCOUNT, '5521999999999'):
            self.assertNotIn(private, stdout + stderr)
        self.assertEqual(self.tree(), before)

    def test_rejects_large_stream_and_redirect_and_never_retries_lost_response(self):
        def lose_response():
            raise httpx.ReadTimeout(f'private fixture {KEY} {USER_ID} {MCP_URL} {CLICKUP_ACCOUNT}')

        class LargeStream(httpx.SyncByteStream):
            def __iter__(self):
                yield b'a' * (512 * 1024)
                yield b'b' * (512 * 1024)
                yield b'c'

        before = self.tree()
        for expected, upstream in (
            ('unknown_session_outcome', lose_response),
            ('unknown_session_outcome', lambda: httpx.Response(502, text=KEY)),
            ('provider_request_rejected:307', lambda: httpx.Response(307, headers={'Location': MCP_URL})),
            ('provider_response_too_large', lambda: httpx.Response(200, stream=LargeStream())),
        ):
            with self.subTest(expected=expected):
                self.upstream = upstream
                self.requests.clear()
                self.assertEqual(self.cli('--apply', exit_code=1), ('', expected + '\n'))
                self.assertEqual(len(self.requests), 1)
                self.assertEqual(self.tree(), before)


if __name__ == '__main__':
    unittest.main()
