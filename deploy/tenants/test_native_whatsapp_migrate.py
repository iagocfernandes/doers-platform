import contextlib
import hashlib
import io
import json
import os
import re
from pathlib import Path
import sqlite3
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import native_whatsapp_migrate as m
import verify_native_whatsapp as verifier


PEOPLE = ('Iago', 'Gustavo', 'Diego')
NUMBERS = ('15550100001', '15550100002', '15550100003')
GROUPS = ('Doers', 'Doers & Gustavo')
GROUP_JIDS = ('12345678901@g.us', '98765432101@g.us')
SCOPE = '00000000-0000-4000-8000-000000000001:00000000-0000-4000-8000-000000000002:default'
SECRET = 'fixture-private-value-15550100099'
SESSION_URL = 'https://mcp.composio.dev/session/private-fixture-path'
SESSION_ID = 'session_fixture'
PROJECT_KEY = 'test-composio-key-fixture'


def config_fixture(root, allow_all='true'):
    (root / 'config').mkdir()
    (root / 'home').mkdir()
    env = f'WHATSAPP_ALLOW_ALL_USERS={allow_all}\nWHATSAPP_MODE=bot\nPRIVATE_KEY="{SECRET}"\n'
    (root / 'config/runtime.env').write_text('DOERS_WHATSAPP_ACCESS_MANAGED=1\n'
                                             'DOERS_WHATSAPP_NATIVE_PRIVATE=1\n' + env)
    (root / 'home/.env').write_text(env)
    whatsapp = dict(enabled=True, dm_policy='open', group_policy='open', allow_from=['*'],
                    extra={'session_path': '/tenant/home/whatsapp/session', 'allowFrom': ['*']})
    (root / 'home/config.yaml').write_text(json.dumps(dict(
        platforms=dict(whatsapp=whatsapp, api_server=dict(enabled=True)),
        whatsapp=dict(allow_from=['*'], free_response_chats=['fixture-private-group']),
        mcp_servers={'example': {'secret': SECRET}},
    )))


def staged_path(output):
    # Read only the line the CLI prints; warnings may follow it on stderr.
    match = re.search(r'^Arquivos encenados em (\S+)$', output, re.M)
    if match is None:
        raise AssertionError('caminho encenado ausente na saída')
    return Path(match.group(1))


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        config_fixture(self.root)
        (self.root / 'state').mkdir()
        self.db = self.root / 'state/whatsapp-access.sqlite'
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            db.executescript('''
                CREATE TABLE wa_policy (scope TEXT PRIMARY KEY, revision INTEGER, policy TEXT);
                CREATE TABLE wa_directory (scope TEXT, id TEXT, kind TEXT, jid TEXT, name TEXT);
            ''')
            people = [dict(name=name, enabled=True, person_id=str(i)) for i, name in enumerate(PEOPLE)]
            groups = [dict(group_id=f'g{i}', enabled=True) for i, _ in enumerate(GROUPS)]
            db.execute('INSERT INTO wa_policy VALUES (?, ?, ?)',
                       (SCOPE, 7, json.dumps(dict(enabled=True, people=people, groups=groups))))
            db.executemany('INSERT INTO wa_directory VALUES (?, ?, ?, ?, ?)', [
                *((SCOPE, str(i), 'person', number + '@s.whatsapp.net', name)
                  for i, (name, number) in enumerate(zip(PEOPLE, NUMBERS))),
                *((SCOPE, f'g{i}', 'group', jid, name)
                  for i, (name, jid) in enumerate(zip(GROUPS, GROUP_JIDS))),
            ])
            db.commit()
        self.args = ['--tenant', 'gustavo', '--groups', 'any']
        for name in PEOPLE:
            self.args.extend(('--person', name))
        for name in GROUPS:
            self.args.extend(('--group', name))

    def run_migration(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with (patch.object(m, 'load_profile', return_value=SimpleNamespace(root=self.root, slug='gustavo')),
              contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr)):
            m.main([*self.args, *args])
        output = stdout.getvalue() + stderr.getvalue()
        for private in (*NUMBERS, *GROUP_JIDS, SECRET, 'fixture-private-group', SESSION_URL, SESSION_ID, PROJECT_KEY):
            self.assertNotIn(private, output)
        return output

    def test_dry_run_reads_sqlite_readonly_and_creates_nothing(self):
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        connect = sqlite3.connect
        with patch.object(m.sqlite3, 'connect', wraps=connect) as opened:
            output = self.run_migration()
        opened.assert_called_once_with(self.db.as_uri() + '?mode=ro', uri=True, timeout=3)
        self.assertIn('<número de Iago>', output)
        self.assertIn('<grupo Doers & Gustavo>', output)
        self.assertIn('ClickUp', output)
        self.assertNotIn('mcp-composio', output)
        self.assertFalse((self.root / 'private-updates').exists())
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob('*') if p.is_file()})

    def test_stage_writes_private_copies_and_preserves_live_inodes_and_values(self):
        original = m.read_config(self.root)
        before = {key: (self.root / key).stat() for key in original}
        with patch.object(m, 'require_root'):
            output = self.run_migration('--stage', '--groups', 'list')
        relative = staged_path(output)
        staged, manifest, files = m.load_stage(self.root, 'gustavo', relative)
        self.assertEqual(m.read_config(self.root), original)
        self.assertEqual(before, {key: (self.root / key).stat() for key in original})
        self.assertEqual(manifest['original'], m.file_hashes(original))
        for path in (staged.parent, staged, *staged.rglob('*')):
            info = path.stat()
            self.assertEqual(info.st_uid, os.geteuid())
            self.assertEqual(stat.S_IMODE(info.st_mode), 0o700 if path.is_dir() else 0o600)
        runtime, home, config = files.values()
        for env in (runtime, home):
            self.assertIn(b'WHATSAPP_ALLOW_ALL_USERS=false\n', env)
            self.assertIn(f'PRIVATE_KEY="{SECRET}"'.encode(), env)
        before_yaml = m.parse_yaml(original['home/config.yaml'].decode())
        config = m.parse_yaml(config.decode())
        self.assertEqual(config['mcp_servers'], before_yaml['mcp_servers'])
        self.assertEqual(config['platforms']['api_server'], before_yaml['platforms']['api_server'])
        platform = config['platforms']['whatsapp']
        for section in (config['whatsapp'], platform, platform['extra']):
            self.assertEqual(section['allow_from'], list(NUMBERS))
            self.assertEqual(section['group_allow_from'], list(GROUP_JIDS))
            self.assertTrue(section['require_mention'])
        self.assertEqual(platform['extra']['bridge_script'], m.IMAGE_BRIDGE)
        self.assertEqual(platform['extra']['allowFrom'], list(NUMBERS))

    def composio_fixture(self):
        relative = Path('private-updates/composio-mcp-fixture')
        folder = self.root / relative
        folder.mkdir(parents=True, mode=0o700)
        m.write_private(folder / 'session.json', json.dumps({
            'session_id': SESSION_ID, 'mcp_url': SESSION_URL, 'created_at': '2026-12-09T12:00:00+00:00',
        }).encode())
        with (self.root / 'config/runtime.env').open('a') as env:
            env.write(f'{verifier.COMPOSIO_KEY_ENV}={PROJECT_KEY}\n')
        return relative

    def test_composio_plan_masks_session_and_explains_default_whatsapp_toolset(self):
        session = self.composio_fixture()
        output = self.run_migration('--composio-session', str(session))
        for label in ('mcp.composio.dev', 'x-api-key', '*CLICKUP_*', 'hermes-whatsapp',
                      'mcp-composio', 'A base usada é hermes-whatsapp'):
            self.assertIn(label, output)
        self.assertEqual(list((self.root / 'private-updates').iterdir()), [self.root / session])

    def test_stages_composio_and_preserves_other_toolsets_and_servers(self):
        session = self.composio_fixture()
        yaml_path = self.root / 'home/config.yaml'
        config = m.parse_yaml(yaml_path.read_text())
        config['platform_toolsets'] = {
            'whatsapp': ['hermes-whatsapp', 'tenant-tools', 'no_mcp'], 'api_server': ['api', 'no_mcp'],
        }
        yaml_path.write_text(json.dumps(config))
        original = m.read_config(self.root)

        with patch.object(m, 'require_root'):
            output = self.run_migration('--composio-session', str(session), '--stage')
        self.assertNotIn('A base usada é hermes-whatsapp', output)
        relative = staged_path(output)
        staged, manifest, files = m.load_stage(self.root, 'gustavo', relative)
        self.assertEqual(m.read_config(self.root), original)
        self.assertEqual(manifest['composio_session_sha256'],
                         hashlib.sha256((self.root / session / 'session.json').read_bytes()).hexdigest())
        prepared = m.parse_yaml(files['home/config.yaml'].decode())
        self.assertEqual(prepared['platform_toolsets'], {
            'whatsapp': ['hermes-whatsapp', 'tenant-tools', 'mcp-composio'], 'api_server': ['api', 'no_mcp'],
        })
        self.assertEqual(prepared['mcp_servers']['example'], config['mcp_servers']['example'])
        self.assertEqual(prepared['mcp_servers']['composio'], {
            'url': SESSION_URL, 'headers': {'x-api-key': '${DOERS_COMPOSIO_API_KEY}'},
            'enabled': True, 'timeout': 30, 'tools': {'include': ['*CLICKUP_*']},
        })
        self.assertNotIn(PROJECT_KEY.encode(), files['home/config.yaml'])
        self.assertNotIn(PROJECT_KEY.encode(), files['home/.env'])
        profile = SimpleNamespace(root=self.root, container='doers-gustavo-runtime', uid=22001, gid=987)
        image = 'sha256:' + 'a' * 64
        with (patch.object(verifier.subprocess, 'check_output', return_value=image),
              patch.object(verifier.subprocess, 'run') as probe):
            verifier.verify(image, profile, config_root=staged)
        probe.assert_called_once()

    def test_refuses_outside_or_nonprivate_composio_session(self):
        relative = self.composio_fixture()
        session = self.root / relative / 'session.json'
        session.chmod(0o644)
        with self.assertRaisesRegex(m.MigrationError, 'arquivo_sessao_composio_invalido'):
            m.load_composio_session(self.root, relative)
        for path in (self.root / relative, Path('private-updates/../composio-mcp-fixture')):
            with self.assertRaisesRegex(m.MigrationError, 'caminho_sessao_composio_invalido'):
                m.load_composio_session(self.root, path)
        session.chmod(0o600)
        session.write_text(session.read_text().replace(SESSION_URL, 'https://composio.dev.example.test/mcp'))
        with self.assertRaisesRegex(m.MigrationError, 'sessao_composio_invalida'):
            m.load_composio_session(self.root, relative)

    def test_checkpointed_wal_dry_run_leaves_no_sidecars(self):
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
        self.run_migration()
        self.assertEqual(list(self.db.parent.iterdir()), [self.db])

    def test_dry_run_sees_committed_live_wal_updates(self):
        with contextlib.closing(sqlite3.connect(self.db)) as writer:
            writer.execute('PRAGMA journal_mode=WAL')
            writer.execute('UPDATE wa_directory SET jid=? WHERE id=?',
                           ('15550100004@s.whatsapp.net', '0'))
            writer.commit()
            numbers, _ = m.identities(self.root, PEOPLE, GROUPS)
        self.assertEqual(numbers[0], '15550100004')

    def test_rejects_non_phone_missing_group_duplicate_identity_and_ambiguous_scope(self):
        for sql, error in (
            ("UPDATE wa_directory SET jid='12345678901@lid' WHERE id='0'", 'pessoa_sem_jid_de_telefone'),
            ("DELETE FROM wa_directory WHERE id='g1'", 'grupo_ausente_ou_ambiguo'),
            ("UPDATE wa_directory SET jid=(SELECT jid FROM wa_directory WHERE id='0') WHERE id='1'",
             'identidades_duplicadas'),
            ("INSERT INTO wa_policy SELECT 'other:binding:default', revision, policy FROM wa_policy",
             'escopo_overlay_ambiguo'),
        ):
            with self.subTest(error=error), contextlib.closing(sqlite3.connect(self.db)) as db:
                old = self.db.read_bytes()
                db.execute(sql)
                db.commit()
                with self.assertRaisesRegex(m.MigrationError, error):
                    m.identities(self.root, PEOPLE, GROUPS)
                self.db.write_bytes(old)

    def test_unknown_tenant_never_reads_state(self):
        with (patch.object(m, 'identities') as identities, patch.object(m, 'read_config') as read,
              contextlib.redirect_stderr(io.StringIO())):
            with self.assertRaises(SystemExit):
                m.main([*self.args, '--tenant', 'unregistered'])
        identities.assert_not_called()
        read.assert_not_called()

    def test_name_mention_patterns_are_preserved(self):
        config = m.read_config(self.root)
        original = m.parse_yaml(config['home/config.yaml'].decode())
        original['platforms']['whatsapp']['extra']['mention_patterns'] = ['(?i)\\bfixture-agent\\b']
        original['whatsapp']['mention_patterns'] = ['(?i)\\bfixture-agent\\b']
        config['home/config.yaml'] = json.dumps(original).encode()
        prepared = m.parse_yaml(m.prepare(config, NUMBERS, GROUP_JIDS, 'any')['home/config.yaml'].decode())
        for section in (prepared['platforms']['whatsapp']['extra'], prepared['whatsapp']):
            self.assertEqual(section['mention_patterns'], ['(?i)\\bfixture-agent\\b'])
        self.assertEqual(prepared['whatsapp']['free_response_chats'], [])

    def test_foreign_hermes_profile_is_never_rewritten(self):
        config = m.read_config(self.root)
        config['home/.env'] += b'HERMES_PROFILE=foreign\n'
        with self.assertRaisesRegex(m.MigrationError, 'perfil_hermes_incompativel'):
            m.prepare(config, NUMBERS, GROUP_JIDS, 'any')
