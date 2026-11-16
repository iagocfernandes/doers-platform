import importlib.util
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4
import httpx

spec = importlib.util.spec_from_file_location('provision_composio', Path(__file__).with_name('provision_composio.py'))
provisioner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provisioner)
ADMIN = 'org_private_TEST_ONLY_123456789'
PROJECT_KEY = 'ak_project_TEST_ONLY_123456789'

class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.admin = self.base / 'admin'
        self.admin.mkdir(mode=0o700)
        self.keyfile = self.admin / 'composio-org.key'
        self.keyfile.write_text(ADMIN)
        self.keyfile.chmod(0o600)
        self.org = str(uuid4())
        self.root = self.tenant(self.org)
        self.calls, self.projects = [], []
        self.lose = False
        self.mask = False
        self.transport = httpx.MockTransport(self.upstream)
    def tenant(self, org):
        root = self.base / org
        (root / 'config').mkdir(parents=True)
        (root / 'config/integration.json').write_text(json.dumps(dict(organization_id=org, agent_id=str(uuid4()))))
        (root / 'config/runtime.env').write_text('OTHER=preserved\n')
        return root
    def upstream(self, request):
        self.calls.append(request)
        self.assertEqual(request.headers['x-org-api-key'], ADMIN)
        self.assertEqual(request.url.host, 'backend.composio.dev')
        self.assertEqual(request.url.scheme, 'https')
        path = request.url.path
        if path.endswith('/list'):
            return httpx.Response(200, json={'data': self.projects, 'next_cursor': None})
        if path.endswith('/new'):
            data = json.loads(request.content)
            self.assertEqual(set(data), {'name', 'should_create_api_key'})
            project = dict(id='pr_' + str(len(self.projects)), name=data['name'], deleted=False)
            self.projects.append(project)
            if self.lose:
                raise httpx.ReadTimeout('FAKE_PROVIDER_SECRET_must_not_print')
            return httpx.Response(200, json=dict(project, api_key=PROJECT_KEY + str(len(self.projects))))
        found = next(item for item in self.projects if path.endswith('/' + item['id']))
        key = 'ak_**masked' if self.mask else PROJECT_KEY + str(self.projects.index(found) + 1)
        return httpx.Response(200, json=dict(found, api_keys=[{'key': key}]))
    def run_apply(self, org=None, root=None):
        return provisioner.provision(org or self.org, root or self.root, self.admin, self.keyfile,
                                     apply=True, transport=self.transport)
    def test_dry_run_has_no_network_no_ledger_no_key_requirement(self):
        result = provisioner.provision(self.org, self.root, self.admin, None, transport=self.transport)
        self.assertEqual(result['state'], 'pending')
        self.assertEqual(self.calls, [])
        self.assertFalse((self.admin / 'composio.sqlite').exists())
        self.assertEqual((self.root / 'config/runtime.env').read_text(), 'OTHER=preserved\n')
    def test_separate_projects_keys_and_idempotency(self):
        original = (self.root / 'config/runtime.env').stat()
        first = self.run_apply()
        installed = (self.root / 'config/runtime.env').stat()
        self.assertEqual((installed.st_uid, installed.st_gid), (original.st_uid, original.st_gid))
        self.assertEqual(first['state'], 'ready')
        self.assertEqual(self.run_apply(), first)
        org2 = str(uuid4())
        root2 = self.tenant(org2)
        second = self.run_apply(org2, root2)
        self.assertNotEqual(first['project_id'], second['project_id'])
        self.assertEqual(len([r for r in self.calls if r.method == 'POST']), 2)
        for root, suffix in ((self.root, '1'), (root2, '2')):
            content = (root / 'config/runtime.env').read_text()
            self.assertIn('OTHER=preserved', content)
            self.assertIn('DOERS_COMPOSIO_API_KEY=' + PROJECT_KEY + suffix, content)
            self.assertNotIn(ADMIN, content)
            self.assertEqual((root / 'config/runtime.env').stat().st_mode & 0o777, 0o600)
        self.assertNotIn(ADMIN, (self.admin / 'composio.sqlite').read_bytes().decode(errors='ignore'))
        self.assertNotIn(PROJECT_KEY, json.dumps(first))
    def test_lost_creation_response_never_reposts_and_recovers_by_verified_name(self):
        self.lose = True
        with self.assertRaises(provisioner.ProvisionError): self.run_apply()
        self.lose = False
        self.assertEqual(self.run_apply()['state'], 'ready')
        self.assertEqual(len([r for r in self.calls if r.method == 'POST']), 1)
    def test_masked_key_or_absent_project_keeps_unknown_pending(self):
        self.lose = True
        with self.assertRaises(provisioner.ProvisionError): self.run_apply()
        self.mask = True
        self.assertEqual(self.run_apply()['reason'], 'project_key_requires_manual_recovery')
        self.assertNotIn('DOERS_COMPOSIO_API_KEY', (self.root / 'config/runtime.env').read_text())
        self.assertEqual(len([r for r in self.calls if r.method == 'POST']), 1)
    def test_preexisting_personal_project_is_not_imported(self):
        self.projects.append(dict(id='pr_personal', name='doers_' + self.org.replace('-', ''), deleted=False))
        with self.assertRaises(provisioner.ProvisionError): self.run_apply()
        self.assertTrue(all(r.method == 'GET' for r in self.calls))
        self.assertNotIn('DOERS_COMPOSIO_API_KEY', (self.root / 'config/runtime.env').read_text())
    def test_binding_mismatch_and_insecure_admin_key_rejected_before_network(self):
        with self.assertRaises(provisioner.ProvisionError): self.run_apply(str(uuid4()))
        self.keyfile.chmod(0o644)
        with self.assertRaises(provisioner.ProvisionError): self.run_apply()
        self.assertEqual(self.calls, [])
    def test_symlink_env_and_admin_key_as_project_key_rejected(self):
        env = self.root / 'config/runtime.env'
        env.unlink()
        env.symlink_to(self.keyfile)
        with self.assertRaises(OSError): self.run_apply()
        env.unlink()
        env.write_text('OTHER=kept\n')
        with self.assertRaises(provisioner.ProvisionError):
            provisioner.install(self.root, self.org, ADMIN, ADMIN)
        self.assertEqual(self.keyfile.read_text(), ADMIN)
    def test_environment_conflict_does_not_replace_existing_key(self):
        env = self.root / 'config/runtime.env'
        env.write_text('DOERS_COMPOSIO_API_KEY=existing_personal_key\n')
        with self.assertRaises(provisioner.ProvisionError): self.run_apply()
        self.assertIn('existing_personal_key', env.read_text())
        self.assertEqual(self.calls, [])

    def test_pending_creation_without_project_never_posts_again(self):
        self.lose = True
        with self.assertRaises(provisioner.ProvisionError): self.run_apply()
        self.projects.clear()
        self.assertEqual(self.run_apply()['reason'], 'unknown_creation_outcome')
        self.assertEqual(len([r for r in self.calls if r.method == 'POST']), 1)
    def test_concurrent_apply_is_rejected_before_any_provider_call(self):
        fd = provisioner.private_file(self.admin / (self.org + '.lock'))
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(provisioner.ProvisionError): self.run_apply()
            self.assertEqual(self.calls, [])
        finally:
            os.close(fd)

if __name__ == '__main__': unittest.main()
