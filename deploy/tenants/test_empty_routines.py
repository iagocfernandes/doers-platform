import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
from deploy.tenants import empty_routines
from deploy.tenants.empty_routines import initialize_empty_store
from backend.hermes import HermesReader,SourceError

class EmptyRoutinesTests(unittest.TestCase):
    def test_missing_fresh_store_becomes_valid_empty_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve();self.assertTrue(initialize_empty_store(home))
            self.assertEqual(HermesReader(home).snapshot()['routines'],[])
            self.assertEqual((home/'cron/jobs.json').stat().st_mode&0o777,0o600)
            self.assertFalse(initialize_empty_store(home))
    def test_existing_corruption_is_never_overwritten_or_masked(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve();(home/'cron').mkdir();store=home/'cron/jobs.json'
            store.write_text('{broken');before=store.read_bytes()
            self.assertFalse(initialize_empty_store(home));self.assertEqual(store.read_bytes(),before)
            with self.assertRaises(SourceError):HermesReader(home).snapshot()
    def test_recovery_store_requires_investigation(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve();(home/'cron').mkdir();(home/'cron/jobs.json.backup').write_text('{}')
            with self.assertRaises(ValueError):initialize_empty_store(home)
            self.assertFalse((home/'cron/jobs.json').exists())
    def test_symlink_cannot_redirect_initialization(self):
        with tempfile.TemporaryDirectory() as tmp,tempfile.TemporaryDirectory() as other:
            home=Path(tmp).resolve();(home/'cron').symlink_to(other,target_is_directory=True)
            with self.assertRaises(ValueError):initialize_empty_store(home)
            self.assertFalse((Path(other)/'jobs.json').exists())

    def test_cli_uses_selected_home_and_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / 'example'
            home = root / 'home'
            home.mkdir(parents=True)
            profile = SimpleNamespace(root=root, uid=home.stat().st_uid, gid=34567)
            with (
                mock.patch('sys.argv', ['empty_routines.py', '--tenant', 'example', '--apply']),
                mock.patch.object(empty_routines, 'load_profile', return_value=profile) as load,
                mock.patch.object(empty_routines, 'os') as system,
                mock.patch.object(empty_routines, 'initialize_empty_store', return_value=True) as initialize,
                mock.patch('builtins.print'),
            ):
                system.geteuid.side_effect = [0, profile.uid]
                empty_routines.main()

            load.assert_called_once_with('example')
            system.setgroups.assert_called_once_with([])
            system.setgid.assert_called_once_with(profile.gid)
            system.setuid.assert_called_once_with(profile.uid)
            initialize.assert_called_once_with(home)
