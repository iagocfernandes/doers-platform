"""Tests for the isolated Office task-manager policy store."""
import sqlite3
import unittest
from uuid import uuid4

from backend.operations import BrokerError
from backend.task_manager_policy import TaskManagerPolicy


ORG = '11111111-1111-4111-8111-111111111111'
OTHER_ORG = '22222222-2222-4222-8222-222222222222'
ACTOR = '33333333-3333-4333-8333-333333333333'
OTHER_ACTOR = '44444444-4444-4444-8444-444444444444'


class TaskManagerPolicyTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.policy = TaskManagerPolicy(self.db)

    def tearDown(self):
        self.db.close()

    def set(self, manager='notion', revision=0, *, actor=ACTOR, key=None):
        return self.policy.set(ORG, actor, manager, revision, key or str(uuid4()))

    def assert_code(self, code, callback):
        with self.assertRaises(BrokerError) as raised:
            callback()
        self.assertEqual(raised.exception.code, code)

    def test_default_is_doers_and_is_organization_scoped(self):
        self.assertEqual(self.policy.get(ORG), {'manager': 'doers', 'revision': 0})
        self.set()
        self.assertEqual(self.policy.get(ORG), {'manager': 'notion', 'revision': 1})
        self.assertEqual(self.policy.get(OTHER_ORG), {'manager': 'doers', 'revision': 0})

    def test_switches_with_compare_and_swap(self):
        selected = self.set()
        self.assertEqual(selected, {'manager': 'notion', 'revision': 1})
        self.assertEqual(self.set('doers', 1), {'manager': 'doers', 'revision': 2})
        self.assert_code('stale_revision', lambda: self.set('notion', 0))
        self.assertEqual(self.policy.get(ORG), {'manager': 'doers', 'revision': 2})

    def test_idempotent_replay_returns_original_snapshot_without_new_revision(self):
        key = str(uuid4())
        first = self.set(key=key)
        self.assertEqual(self.set(key=key), first)
        self.assertEqual(self.policy.get(ORG), first)
        self.assert_code('idempotency_conflict', lambda: self.set('doers', 0, key=key))
        self.assertEqual(self.set('doers', 1, actor=OTHER_ACTOR, key=key), {'manager': 'doers', 'revision': 2})

    def test_rejects_invalid_boundaries_without_writing(self):
        cases = [
            lambda: self.policy.get('bad'),
            lambda: self.policy.set(ORG, ACTOR, 'clickup', 0, str(uuid4())),
            lambda: self.policy.set(ORG, ACTOR, 'notion', True, str(uuid4())),
            lambda: self.policy.set(ORG, 'bad', 'notion', 0, str(uuid4())),
            lambda: self.policy.set(ORG, ACTOR, 'notion', 0, 'bad'),
        ]
        for callback in cases:
            with self.subTest(callback=callback):
                self.assert_code('invalid_change', callback)
        self.assertEqual(self.policy.get(ORG), {'manager': 'doers', 'revision': 0})
