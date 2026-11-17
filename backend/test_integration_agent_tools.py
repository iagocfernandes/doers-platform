"""Trusted agent bridge tests: only local fixtures and injected private clients."""
import copy
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.integration_agent_tools import IntegrationAgentTools
from backend.integration_configurations import IntegrationConfigurationStore
from backend.integration_runtime import IntegrationRuntime
from backend.operations import BrokerError
from backend.test_integration_runtime import ACTOR, SCOPE, MemoryVault, FakeProtocols, configuration, SCHEMA


class PrivateClient:
    def __init__(self, runtime):
        self.runtime, self.calls, self.transform = runtime, [], None
    def request(self, operation, organization, agent, *, profile_id, actor_id, configuration_id=None, body=None):
        self.calls.append(dict(operation=operation, organization_id=organization, agent_id=agent,
                               profile_id=profile_id, actor_id=actor_id, configuration_id=configuration_id, body=copy.deepcopy(body)))
        if (organization, agent, profile_id) != tuple(self.runtime.store.scope):
            raise AssertionError('Fixture scope mismatch')
        if operation == 'integration_runtime_snapshot':
            value = self.runtime.snapshot(actor_id)
        elif operation == 'integration_runtime_status':
            value = self.runtime.status(actor_id, configuration_id)
        elif operation == 'integration_runtime_execute':
            value = self.runtime.execute(actor_id, configuration_id, **body)
        else:
            raise AssertionError('Unexpected operation')
        value = dict(value, runtime_available=True)
        return self.transform(operation, value) if self.transform else value


class AgentBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        dns = patch.object(socket, 'getaddrinfo', side_effect=AssertionError('network forbidden'))
        dns.start(); self.addCleanup(dns.stop)
        connect = patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden'))
        connect.start(); self.addCleanup(connect.stop)
        self.vault = MemoryVault()
        self.store = IntegrationConfigurationStore(Path(self.temp.name) / 'fixture.sqlite', SCOPE, self.vault)
        self.addCleanup(self.store.db.close)
        self.protocols = FakeProtocols()
        self.runtime = IntegrationRuntime(self.store, self.protocols)
        self.identifier = self.store.mutate(ACTOR, dict(configuration=configuration(), expected_revision=0, idempotency_key=str(uuid4())))['configurations'][0]['id']
        self.runtime.authorize(ACTOR, self.identifier, 1, str(uuid4()))
        self.runtime.verify(ACTOR, self.identifier, 1, str(uuid4()))
        self.client = PrivateClient(self.runtime)
        self.approvals = []
        self.bridge = self.make_bridge(lambda context: self.approvals.append(context) or True)

    def make_bridge(self, approve=None, **changes):
        options = dict(organization_id=SCOPE[0], agent_id=SCOPE[1], profile_id=SCOPE[2], actor_id=ACTOR, approve=approve)
        options.update(changes)
        return IntegrationAgentTools(self.client, **options)

    def handle(self):
        return self.bridge.catalog()[0]['name']

    def assertCode(self, code, function):
        with self.assertRaises(BrokerError) as error:
            function()
        self.assertEqual(error.exception.code, code)

    def executions(self):
        return [call for call in self.client.calls if call['operation'] == 'integration_runtime_execute']

    def test_constructor_is_opt_in_and_validates_exact_profile_context(self):
        self.assertEqual(self.client.calls, [])
        for profile in ('', '../sales', 'Sales', 'a' * 65, None):
            with self.assertRaises(ValueError):
                self.make_bridge(profile_id=profile)
        with self.assertRaises(ValueError):
            self.make_bridge(approve=True)
        self.assertEqual(self.client.calls, [])
        catalog = self.bridge.catalog()
        self.assertTrue(catalog[0]['requires_approval'])
        self.assertEqual(catalog[0]['input_schema'], SCHEMA)
        for call in self.client.calls:
            self.assertEqual((call['organization_id'], call['agent_id'], call['profile_id'], call['actor_id']), (*SCOPE, ACTOR))

    def test_only_exact_true_from_trusted_human_callback_can_approve(self):
        handle = self.handle()
        for approve in (None, lambda _: False, lambda _: 1, lambda _: {'approved': True}):
            bridge = self.make_bridge(approve)
            self.assertCode('integration_approval_required', lambda: bridge.call(handle, {'text': 'ok'}))
        # A model argument cannot substitute for a trusted approval callback.
        self.protocols.proof['tools'][0]['input_schema'] = {'type': 'object', 'additionalProperties': True}
        self.runtime.verify(ACTOR, self.identifier, 1, str(uuid4()))
        self.assertCode('integration_approval_required', lambda: self.make_bridge().call(handle, {'approved': True}))
        def failing(context):
            raise RuntimeError('LOCAL_PRIVATE_APPROVAL_FIXTURE')
        self.assertCode('integration_approval_required', lambda: self.make_bridge(failing).call(handle, {'text': 'ok'}))
        self.assertEqual(self.executions(), [])

    def test_fresh_revision_and_approval_context_are_used_for_every_call(self):
        handle = self.handle()
        edited = configuration(); edited.update(id=self.identifier, name='Edited fixture', credentials={})
        self.store.mutate(ACTOR, dict(configuration=edited, expected_revision=1, idempotency_key=str(uuid4())))
        self.assertCode('integration_unknown_tool', lambda: self.bridge.call(handle, {'text': 'ok'}))
        self.assertEqual(self.approvals, [])
        self.runtime.authorize(ACTOR, self.identifier, 2, str(uuid4()))
        self.runtime.verify(ACTOR, self.identifier, 2, str(uuid4()))
        result = self.bridge.call(handle, {'text': 'ok'})
        self.assertEqual(result['execution']['status'], 'complete')
        self.assertEqual(self.approvals[-1], dict(organization_id=SCOPE[0], agent_id=SCOPE[1], profile_id=SCOPE[2], actor_id=ACTOR,
                         configuration_id=self.identifier, tool_name='fixture.read', revision=2, arguments={'text': 'ok'}))
        self.assertEqual(self.executions()[-1]['body']['expected_revision'], 2)

    def test_configuration_changed_while_approving_is_refused_by_runtime(self):
        handle = self.handle()
        def approve(context):
            edited = configuration(); edited.update(id=self.identifier, credentials={})
            self.store.mutate(ACTOR, dict(configuration=edited, expected_revision=1, idempotency_key=str(uuid4())))
            return True
        bridge = self.make_bridge(approve)
        self.assertCode('revision_conflict', lambda: bridge.call(handle, {'text': 'ok'}))
        self.assertEqual(len([call for call in self.protocols.calls if call[0] == 'execute']), 0)

    def test_forged_scope_rejected_at_snapshot_status_and_execution(self):
        handle = self.handle()
        for operation in ('integration_runtime_snapshot', 'integration_runtime_status', 'integration_runtime_execute'):
            for field in ('organization_id', 'agent_id', 'profile_id'):
                def forge(op, value, operation=operation, field=field):
                    if op == operation:
                        value[field] = 'other-profile' if field == 'profile_id' else str(uuid4())
                    return value
                self.client.transform = forge
                self.assertCode('integration_response_invalid', lambda: self.bridge.call(handle, {'text': 'ok'}))
        self.client.transform = None

    def test_catalog_status_revision_state_and_identifier_must_match(self):
        changes = [dict(revision=2), dict(revision=True), dict(id=str(uuid4())), dict(state='authorized'), dict(verification='not_verified')]
        for change in changes:
            def forge(operation, value, change=change):
                if operation == 'integration_runtime_status':
                    value['connection'].update(change)
                return value
            self.client.transform = forge
            self.assertCode('integration_response_invalid', self.bridge.catalog)
        self.assertEqual(self.executions(), [])

    def test_private_extras_are_projected_out_and_result_secrets_are_redacted(self):
        handle = self.handle()
        def inject(operation, value):
            value['credential_ref'] = 'PRIVATE_REFERENCE_ONLY'
            value['access_token'] = 'PRIVATE_ACCESS_ONLY'
            if operation == 'integration_runtime_status':
                value['connection']['tools'][0]['access_token'] = 'PRIVATE_TOOL_EXTRA_ONLY'
            if operation == 'integration_runtime_execute':
                value['connection']['private_ref'] = 'PRIVATE_CONNECTION_ONLY'
                value['execution']['private_ref'] = 'PRIVATE_EXECUTION_ONLY'
                value['execution']['result'] = {'access_token': 'PRIVATE_RESULT_ONLY', 'nested': [{'text': 'Bearer PRIVATE_BEARER_ONLY'}]}
            return value
        self.client.transform = inject
        catalog = self.bridge.catalog()
        result = self.bridge.call(handle, {'text': 'ok'})
        serialized = json.dumps(catalog) + json.dumps(result)
        for secret in ('PRIVATE_REFERENCE_ONLY', 'PRIVATE_ACCESS_ONLY', 'PRIVATE_TOOL_EXTRA_ONLY', 'PRIVATE_CONNECTION_ONLY',
                       'PRIVATE_EXECUTION_ONLY', 'PRIVATE_RESULT_ONLY', 'PRIVATE_BEARER_ONLY'):
            self.assertNotIn(secret, serialized)
        self.assertEqual(set(result), {'organization_id', 'agent_id', 'profile_id', 'connection', 'execution'})

    def test_metadata_schema_names_and_description_limits_fail_closed(self):
        changes = [dict(name='invalid tool'), dict(description='x' * 1001), dict(description='invalid\x00text'),
                   dict(input_schema={'type': 'object', '$ref': 'https://schema.example.com/tool'}),
                   dict(input_schema={'type': 'string'}), dict(input_schema={'description': 'no type'})]
        for change in changes:
            def forge(operation, value, change=change):
                if operation == 'integration_runtime_status':
                    value['connection']['tools'][0].update(change)
                return value
            self.client.transform = forge
            self.assertCode('integration_response_invalid', self.bridge.catalog)
        def duplicate(operation, value):
            if operation == 'integration_runtime_status':
                value['connection']['tools'] *= 2
            return value
        self.client.transform = duplicate
        self.assertCode('integration_response_invalid', self.bridge.catalog)

    def test_repeated_key_is_forwarded_and_runtime_performs_one_execution(self):
        handle, key = self.handle(), str(uuid4())
        first = self.bridge.call(handle, {'text': 'ok'}, idempotency_key=key)
        second = self.bridge.call(handle, {'text': 'ok'}, idempotency_key=key)
        self.assertEqual(first, second)
        self.assertEqual([call['body']['idempotency_key'] for call in self.executions()], [key, key])
        self.assertEqual(len([call for call in self.protocols.calls if call[0] == 'execute']), 1)
        self.assertEqual(len(self.approvals), 2)
        self.assertCode('idempotency_conflict', lambda: self.bridge.call(handle, {'text': 'different'}, idempotency_key=key))

    def test_invalid_arguments_and_key_never_request_human_approval(self):
        handle = self.handle()
        for arguments in (None, {'text': 'x' * 5000}, {'text': float('nan')}, {'text': 'ok', 1: 'bad'}):
            self.assertCode('integration_invalid_input', lambda: self.bridge.call(handle, arguments))
        for key in ('', 'invalid', 7):
            self.assertCode('integration_invalid_input', lambda: self.bridge.call(handle, {'text': 'ok'}, idempotency_key=key))
        self.assertCode('integration_invalid_arguments', lambda: self.bridge.call(handle, {}))
        self.assertEqual(self.approvals, [])
        self.assertEqual(self.executions(), [])

    def test_callback_cannot_mutate_approved_arguments_before_execution(self):
        handle = self.handle()
        def approve(context):
            context['arguments']['text'] = 'mutated'
            context['revision'] = 99
            return True
        self.make_bridge(approve).call(handle, {'text': 'ok'})
        self.assertEqual(self.executions()[-1]['body']['arguments'], {'text': 'ok'})
        self.assertEqual(self.executions()[-1]['body']['expected_revision'], 1)

    def test_unavailable_runtime_exposes_no_tools(self):
        self.client.transform = lambda operation, value: dict(value, runtime_available=False)
        self.assertEqual(self.bridge.catalog(), [])

    def test_response_limits_and_execution_identity_are_enforced(self):
        handle = self.handle()
        def oversized(operation, value):
            if operation == 'integration_runtime_execute':
                value['execution']['result'] = {'text': 'x' * 9000}
            return value
        self.client.transform = oversized
        self.assertCode('integration_response_invalid', lambda: self.bridge.call(handle, {'text': 'ok'}))
        def foreign_execution(operation, value):
            if operation == 'integration_runtime_execute':
                value['execution']['id'] = str(uuid4())
            return value
        self.client.transform = foreign_execution
        self.assertCode('integration_response_invalid', lambda: self.bridge.call(handle, {'text': 'ok'}))
        def unavailable(operation, value):
            if operation == 'integration_runtime_status':
                value['runtime_available'] = False
            return value
        self.client.transform = unavailable
        self.assertCode('integration_response_invalid', self.bridge.catalog)
        def collection_limit(operation, value):
            if operation == 'integration_runtime_snapshot':
                value['connections'] *= 25
            return value
        self.client.transform = collection_limit
        self.assertCode('integration_response_invalid', self.bridge.catalog)


if __name__ == '__main__':
    unittest.main()
