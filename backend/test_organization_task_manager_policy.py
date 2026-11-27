"""Offline central task-manager authority and fixed-runtime broker tests."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os
import tempfile
from threading import Thread
import unittest
from uuid import uuid4

from backend.integration_configuration_service import IntegrationConfigurationService
from backend.operations import BrokerError, OperationClient
from backend.organization_task_manager_policy import (
    LEASE_ACQUIRE, LEASE_FINISH, POLICY_GET, POLICY_SET,
    OrganizationTaskManagerPolicy, TaskManagerPolicyClient, TaskManagerRuntimeBroker,
    RUNTIME_REGISTER,
)
from backend.task_manager_runtime_service import configured_servers


ORG = '11111111-1111-4111-8111-111111111111'
OTHER_ORG = '22222222-2222-4222-8222-222222222222'
AGENT = '33333333-3333-4333-8333-333333333333'
OTHER_AGENT = '44444444-4444-4444-8444-444444444444'
ACTOR = '55555555-5555-4555-8555-555555555555'


def key():
    return str(uuid4())


class OrganizationTaskManagerPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name).resolve() / 'policy.sqlite'
        self.ready = True
        self.policy = OrganizationTaskManagerPolicy(
            self.database, runtime_readiness=lambda organization: self.ready and organization == ORG,
            activation_enabled=True)
        self.addCleanup(self.policy.close)

    def assert_code(self, code, callback):
        with self.assertRaises(BrokerError) as raised:
            callback()
        self.assertEqual(raised.exception.code, code)

    def test_runtime_coverage_is_required_and_failure_is_closed(self):
        self.ready = False
        self.assertEqual(self.policy.get(ORG), {'manager': 'doers', 'revision': 0})
        self.assert_code('task_manager_runtime_unavailable', lambda: self.policy.set(
            ORG, ACTOR, 'notion', 0, key()))
        self.policy.runtime_readiness = lambda _organization: (_ for _ in ()).throw(RuntimeError('directory down'))
        self.assertFalse(self.policy.runtime_ready(ORG))
        self.assertEqual(self.policy.get(ORG), {'manager': 'doers', 'revision': 0})

    def test_policy_is_org_scoped_cas_and_idempotent(self):
        command = key()
        selected = self.policy.set(ORG, ACTOR, 'notion', 0, command)
        self.assertEqual(selected, {'manager': 'notion', 'revision': 1})
        self.assertEqual(self.policy.set(ORG, ACTOR, 'notion', 0, command), selected)
        self.assertEqual(self.policy.get(OTHER_ORG), {'manager': 'doers', 'revision': 0})
        self.assert_code('idempotency_conflict', lambda: self.policy.set(
            ORG, ACTOR, 'doers', 0, command))
        self.assert_code('stale_revision', lambda: self.policy.set(
            ORG, ACTOR, 'doers', 0, key()))

    def test_pending_lease_has_no_timeout_and_blocks_policy_until_reconciled(self):
        selected = self.policy.set(ORG, ACTOR, 'notion', 0, key())
        operation = key()
        lease = self.policy.acquire(ORG, AGENT, 'default', 'notion', selected['revision'], operation)
        self.assertEqual(lease['state'], 'pending')
        self.assertNotIn('expires_at', lease)
        self.assertEqual(self.policy.acquire(
            ORG, AGENT, 'default', 'notion', selected['revision'], operation), lease)
        self.assert_code('task_manager_policy_busy', lambda: self.policy.set(
            ORG, ACTOR, 'doers', selected['revision'], key()))

        # A process restart cannot silently release an uncertain write.
        self.policy.close()
        self.policy = OrganizationTaskManagerPolicy(
            self.database, runtime_readiness=lambda organization: organization == ORG,
            activation_enabled=True)
        self.assert_code('task_manager_policy_busy', lambda: self.policy.set(
            ORG, ACTOR, 'doers', selected['revision'], key()))
        completed = self.policy.finish(ORG, AGENT, 'default', lease['lease_id'], 'completed')
        self.assertEqual(completed['state'], 'completed')
        self.assertEqual(self.policy.finish(
            ORG, AGENT, 'default', lease['lease_id'], 'completed'), completed)
        self.assert_code('task_manager_lease_outcome_conflict', lambda: self.policy.finish(
            ORG, AGENT, 'default', lease['lease_id'], 'aborted'))
        self.assertEqual(self.policy.set(
            ORG, ACTOR, 'doers', selected['revision'], key()), {'manager': 'doers', 'revision': 2})

    def test_runtime_broker_fixes_identity_and_has_no_setter(self):
        broker = TaskManagerRuntimeBroker(self.policy, ORG, AGENT, ('default', 'finance'))
        snapshot = broker.request(POLICY_GET, ORG, AGENT, profile_id='finance')
        self.assertEqual((snapshot['organization_id'], snapshot['agent_id'], snapshot['profile_id']),
                         (ORG, AGENT, 'finance'))
        self.assertTrue(snapshot['runtime_ready'])
        for scope in ((OTHER_ORG, AGENT), (ORG, OTHER_AGENT)):
            self.assert_code('not_found', lambda scope=scope: broker.request(
                POLICY_GET, *scope, profile_id='default'))
        self.assert_code('invalid_change', lambda: broker.request(
            POLICY_SET, ORG, AGENT, profile_id='default', manager='notion',
            expected_revision=0, idempotency_key=key()))
        lease = broker.request(LEASE_ACQUIRE, ORG, AGENT, profile_id='default',
                               manager='doers', expected_revision=0, operation_key=key())
        self.assertEqual(lease['state'], 'pending')
        finished = broker.request(LEASE_FINISH, ORG, AGENT, profile_id='default',
                                  lease_id=lease['lease_id'], outcome='aborted')
        self.assertEqual(finished['state'], 'aborted')

    def test_concurrent_changes_share_one_serial_transaction(self):
        def change(manager):
            try:
                return self.policy.set(ORG, ACTOR, manager, 0, key())['revision']
            except BrokerError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(change, ['notion', 'doers'] * 4))
        self.assertEqual(results.count(1), 1)
        self.assertEqual(results.count('stale_revision'), 7)

    def test_office_client_holds_fence_through_context_and_keeps_uncertain_pending(self):
        broker = TaskManagerRuntimeBroker(self.policy, ORG, AGENT)
        client = TaskManagerPolicyClient(broker)
        operation = key()
        with client.lease(ORG, AGENT, 'default', 'doers', 0, operation) as lease:
            self.assertEqual(lease['state'], 'pending')
            self.assert_code('task_manager_policy_busy', lambda: self.policy.set(
                ORG, ACTOR, 'notion', 0, key()))
        self.assertEqual(self.policy.set(ORG, ACTOR, 'notion', 0, key())['revision'], 1)
        self.assert_code('task_manager_policy_unavailable', lambda: (
            client.lease(ORG, AGENT, 'default', 'doers', 0, operation).__enter__()))

        failed = key()
        with self.assertRaisesRegex(RuntimeError, 'uncertain'):
            with client.lease(ORG, AGENT, 'default', 'notion', 1, failed):
                raise RuntimeError('uncertain')
        self.assert_code('task_manager_policy_busy', lambda: self.policy.set(
            ORG, ACTOR, 'doers', 1, key()))


class IntegrationConfigurationTaskManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.entries = [
            {'organization_id': ORG, 'agent_id': AGENT, 'profiles': ['default', 'finance']},
            {'organization_id': ORG, 'agent_id': OTHER_AGENT},
            {'organization_id': OTHER_ORG, 'agent_id': AGENT},
        ]

    def test_service_shares_org_policy_across_agents_and_preserves_profile_scope(self):
        service = IntegrationConfigurationService(
            self.entries, self.root / 'service',
            task_manager_runtime_readiness=lambda organization: organization == ORG,
            task_manager_activation_enabled=True)
        self.addCleanup(service.close)
        selected = service.request(
            POLICY_SET, ORG, AGENT, actor_id=ACTOR, profile_id='finance',
            idempotency_key=key(), manager='notion', expected_revision=0)
        self.assertEqual((selected['manager'], selected['revision'], selected['profile_id']),
                         ('notion', 1, 'finance'))
        shared = service.request(POLICY_GET, ORG, OTHER_AGENT, actor_id=ACTOR)
        self.assertEqual((shared['manager'], shared['revision']), ('notion', 1))
        self.assertTrue(shared['runtime_ready'])
        isolated = service.request(POLICY_GET, OTHER_ORG, AGENT, actor_id=ACTOR)
        self.assertEqual((isolated['manager'], isolated['revision']), ('doers', 0))
        self.assertFalse(isolated['runtime_ready'])

    def test_service_without_complete_authenticated_directory_never_enables_set(self):
        service = IntegrationConfigurationService(
            self.entries, self.root / 'unready',
            task_manager_runtime_readiness=lambda _organization: True)
        self.addCleanup(service.close)
        snapshot = service.request(POLICY_GET, ORG, AGENT, actor_id=ACTOR)
        self.assertFalse(snapshot['runtime_ready'])
        with self.assertRaises(BrokerError) as raised:
            service.request(POLICY_SET, ORG, AGENT, actor_id=ACTOR,
                            idempotency_key=key(), manager='notion', expected_revision=0)
        self.assertEqual(raised.exception.code, 'task_manager_runtime_unavailable')

    def test_unix_registrations_are_visible_to_the_shared_configuration_service(self):
        state = self.root / 'linked-service'
        service = IntegrationConfigurationService(
            self.entries, state, task_manager_activation_enabled=True)
        runtime = OrganizationTaskManagerPolicy(
            state / 'task-manager.sqlite', activation_enabled=True)
        revision = key()
        directory = {'directory_revision': revision, 'complete': True, 'organizations': [{
            'organization_id': ORG,
            'agents': [
                {'agent_id': AGENT, 'profiles': ['default'],
                 'socket': str(self.root / 'linked-a' / 'broker.sock'), 'peer_uid': os.getuid()},
                {'agent_id': OTHER_AGENT, 'profiles': ['default'],
                 'socket': str(self.root / 'linked-b' / 'broker.sock'), 'peer_uid': os.getuid()},
            ],
        }]}
        servers = configured_servers(runtime, directory)
        threads = [Thread(target=server.serve_forever, daemon=True) for server in servers]
        try:
            for thread in threads: thread.start()
            for server, agent in zip(servers, (AGENT, OTHER_AGENT)):
                OperationClient(server.server_address).request(
                    RUNTIME_REGISTER, ORG, agent, profile_id='default',
                    directory_revision=revision, runtime_instance=key())
            snapshot = service.request(POLICY_GET, ORG, AGENT, actor_id=ACTOR)
            self.assertTrue(snapshot['runtime_ready'])
            selected = service.request(
                POLICY_SET, ORG, AGENT, actor_id=ACTOR, idempotency_key=key(),
                manager='notion', expected_revision=0)
            self.assertEqual((selected['manager'], selected['revision']), ('notion', 1))
        finally:
            for server in servers: server.shutdown()
            for server in servers: server.server_close()
            runtime.close(); service.close()


class RuntimePolicyUnixIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.revision = key()
        self.policy = OrganizationTaskManagerPolicy(
            self.root / 'shared.sqlite', registration_ttl=90, activation_enabled=True)
        self.addCleanup(self.policy.close)
        self.servers, self.threads = [], []
        self.addCleanup(self.stop_servers)

    def stop_servers(self):
        for server in self.servers:
            server.shutdown(); server.server_close()
        self.servers, self.threads = [], []

    def start(self, agents, *, revision=None, complete=True):
        revision = revision or self.revision
        directory = {'directory_revision': revision, 'complete': complete, 'organizations': [{
            'organization_id': ORG,
            'agents': [{'agent_id': agent, 'profiles': ['default'],
                        'socket': str(self.root / ('r' + str(index)) / 'broker.sock'),
                        'peer_uid': os.getuid()} for index, agent in enumerate(agents)],
        }]}
        self.servers = configured_servers(self.policy, directory)
        self.threads = [Thread(target=server.serve_forever, daemon=True) for server in self.servers]
        for thread in self.threads: thread.start()
        return revision

    def register(self, index, agent, revision, instance=None):
        return OperationClient(self.servers[index].server_address).request(
            RUNTIME_REGISTER, ORG, agent, profile_id='default',
            directory_revision=revision, runtime_instance=instance or key())

    def test_af_unix_listener_fixes_identity_and_requires_complete_fresh_roster(self):
        revision = self.start([AGENT, OTHER_AGENT])
        first = OperationClient(self.servers[0].server_address)
        initial = first.request(POLICY_GET, ORG, AGENT, profile_id='default')
        self.assertFalse(initial['runtime_ready'])
        with self.assertRaises(BrokerError) as spoofed:
            first.request(POLICY_GET, ORG, OTHER_AGENT, profile_id='default')
        self.assertEqual(spoofed.exception.code, 'not_found')

        self.register(0, AGENT, revision)
        self.assertFalse(first.request(POLICY_GET, ORG, AGENT, profile_id='default')['runtime_ready'])
        self.register(1, OTHER_AGENT, revision)
        self.assertTrue(first.request(POLICY_GET, ORG, AGENT, profile_id='default')['runtime_ready'])

        # A versioned directory that adds an agent invalidates every old heartbeat.
        self.stop_servers()
        added, next_revision = str(uuid4()), key()
        self.start([AGENT, OTHER_AGENT, added], revision=next_revision)
        self.register(0, AGENT, next_revision)
        self.register(1, OTHER_AGENT, next_revision)
        self.assertFalse(OperationClient(self.servers[0].server_address).request(
            POLICY_GET, ORG, AGENT, profile_id='default')['runtime_ready'])
        self.register(2, added, next_revision)
        self.assertTrue(OperationClient(self.servers[0].server_address).request(
            POLICY_GET, ORG, AGENT, profile_id='default')['runtime_ready'])

    def test_incomplete_directory_cannot_register_or_enable_selection(self):
        revision = self.start([AGENT], complete=False)
        with self.assertRaises(BrokerError) as unavailable:
            self.register(0, AGENT, revision)
        self.assertEqual(unavailable.exception.code, 'task_manager_runtime_unavailable')
        self.assertFalse(self.policy.runtime_ready(ORG))


if __name__ == '__main__':
    unittest.main()
