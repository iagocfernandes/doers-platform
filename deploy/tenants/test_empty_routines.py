import json
from pathlib import Path
import tempfile
import unittest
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
