"""Temporary-filesystem tests only; never installs or deploys production."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

SCRIPT=Path(__file__).with_name('publish-office-auto-only.py')
spec=importlib.util.spec_from_file_location('upgrade',SCRIPT)
u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
ORIGINAL=Path(__file__).with_name('install-panel-publisher.py').read_bytes()

class ApprovalTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
  self.worker=self.root/'publisher.py';self.worker.write_bytes(ORIGINAL)
  self.private=self.root/'private';self.private.mkdir()
  (self.private/'build').mkdir();(self.private/'build/stale.txt').write_text('not part of new payload')
  self.requests=self.root/'requests';self.requests.mkdir()
  self.status=self.root/'status.json';self.status.write_text(json.dumps({'state':'deployed','release_commit':'796d4139e3afd94b64f3c7cf02af266690bdc9fe'}))
  self.current=b'services:\n  panel:\n    image: doers-platform:20261114-office-brasilia-796d413\n'
  self.before=b'services:\n  panel:\n    image: doers-platform:20261114-mobile-labels\n'
  self.compose=self.root/'compose.yml';self.compose.write_bytes(self.current)
  (self.private/'compose.before.yml').write_bytes(self.before)
  self.calls=[];self.deploy_calls=0;self.busy=False;self.fail=False
  self.load_original=u.load
  self.patchers=[patch.object(u,'WORKER',self.worker),patch.object(u,'load',side_effect=self.load),patch.object(u.os,'geteuid',return_value=0)]
  for p in self.patchers:p.start()
 def tearDown(self):
  for p in reversed(self.patchers):p.stop()
  self.temp.cleanup()
 def run_command(self,args):
  self.calls.append(args)
  if 'show' in args:return 'active' if self.busy else 'inactive'
  return ''
 def deploy(self):
  self.deploy_calls+=1
  if self.fail:raise RuntimeError('synthetic deployment failure')
  return {'state':'deployed','public_assets_verified':1,'backend_unchanged':True}
 def load(self,source):
  m=self.load_original(source)
  m.PRIVATE=self.private;m.STATE=self.root;m.REQUESTS=self.requests;m.STATUS=self.status;m.CODE=self.worker;m.COMPOSE=self.compose
  m.trusted=lambda *args,**kwargs:None;m.check_base=lambda:None;m.run=self.run_command;m.deploy=self.deploy
  m.verify_deployed_identity=lambda:None;m.wait_healthy=lambda:None;m.verify_public=lambda payload:None
  return m
 def main(self):
  with redirect_stdout(io.StringIO()):u.main()
 def test_fixed_approval_preserves_backups_and_can_be_confirmed_idempotently(self):
  expected=u.build_worker(ORIGINAL);self.main()
  self.assertEqual(self.worker.read_bytes(),expected)
  self.assertEqual((self.private/'worker-before-auto-only.py').read_bytes(),ORIGINAL)
  self.assertEqual((self.private/'compose-before-auto-only.yml').read_bytes(),self.before)
  self.assertEqual((self.private/'compose.before.yml').read_bytes(),self.current)
  self.assertEqual((self.private/'build-before-auto-only/stale.txt').read_text(),'not part of new payload')
  self.assertFalse((self.private/'build').exists(),'previous context must not leak into new image')
  self.assertEqual(json.loads(self.status.read_text())['state'],'deployed')
  self.assertEqual(self.deploy_calls,1);self.main();self.assertEqual(self.deploy_calls,1)
  self.assertTrue(any('stop' in c for c in self.calls));self.assertTrue(any('start' in c for c in self.calls))
  self.assertFalse(any('restart' in c for c in self.calls))
 def test_busy_service_is_not_killed_or_overwritten(self):
  self.busy=True
  with self.assertRaisesRegex(RuntimeError,'busy'):self.main()
  self.assertEqual(self.worker.read_bytes(),ORIGINAL);self.assertEqual(self.deploy_calls,0)
  self.assertFalse((self.private/'worker-before-auto-only.py').exists())
 def test_failure_is_recorded_and_cannot_blindly_repeat(self):
  self.fail=True
  with self.assertRaisesRegex(RuntimeError,'synthetic'):self.main()
  self.assertEqual(json.loads(self.status.read_text())['state'],'failed')
  with self.assertRaisesRegex(RuntimeError,'not confirmed'):self.main()
  self.assertEqual(self.deploy_calls,1)
 def test_unexpected_worker_is_rejected_before_any_change(self):
  self.worker.write_bytes(b'not the approved publisher')
  with self.assertRaisesRegex(RuntimeError,'identity changed'):self.main()
  self.assertEqual(self.calls,[]);self.assertEqual(self.deploy_calls,0)

if __name__=='__main__':unittest.main(verbosity=2)
