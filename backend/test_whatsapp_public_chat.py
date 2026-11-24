import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend.whatsapp_public_chat import (
    ACTION_FAILED, LIMIT_REACHED, MAX_HISTORY, MAX_ROUNDS, PublicAccessDenied,
    PublicChatUnavailable, PublicResponder, NativePublicTransport, UNAVAILABLE,
    _native_runtime, _ModelFailure, DelegationApplied,
)


def call(name, args=None, call_id='call_1'):
    return dict(text='', tool_calls=[dict(id=call_id, name=name, arguments=json.dumps(args or {}))])


class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def complete(self, **request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class PublicResponderTests(unittest.TestCase):
    def responder(self, transport, actions=None, authorize=None):
        return PublicResponder(transport, actions=actions, authorize=authorize or (lambda *_: True))

    @patch('backend.whatsapp_public_chat.time.sleep')
    def test_retry_after_tool_keeps_result_and_does_not_replay_the_action(self, sleep):
        action = Mock(return_value={'id': 'PRIVATE_TASK'})
        transport = FakeTransport(
            call('create_task', {'title': 'PRIVATE_TITLE'}),
            _ModelFailure('provider_connection', retry_delay=0.5),
            dict(text='Tarefa criada.'),
        )
        with self.assertLogs('backend.whatsapp_public_chat', 'WARNING') as logs:
            result = self.responder(transport, {'create_task': action}).reply(
                'PRIVATE_MESSAGE', [], {'capabilities': ['create_task'], 'is_group': False})
        self.assertEqual(result, 'Tarefa criada.')
        self.assertEqual(transport.requests[1], transport.requests[2])
        self.assertIn('PRIVATE_TASK', transport.requests[2]['messages'][-1]['content'])
        action.assert_called_once()
        sleep.assert_called_once_with(0.5)
        self.assertIn('outcome=retrying reason=provider_connection', logs.output[0])
        self.assertIn('outcome=recovered reason=provider_connection', logs.output[1])
        self.assertEqual(logs.output[0].split('trace=')[1], logs.output[1].split('trace=')[1])
        self.assertNotIn('PRIVATE_', '\n'.join(logs.output))

    @patch('backend.whatsapp_public_chat.time.sleep')
    def test_one_retry_per_turn_even_across_tool_rounds(self, sleep):
        action = Mock(return_value={'id': 'a'})
        transport = FakeTransport(dict(text='  '), call('get_task', {'task_id': 'a'}),
                                  _ModelFailure('provider_stream_ended', retry_delay=0.5))
        with self.assertLogs('backend.whatsapp_public_chat', 'WARNING') as logs:
            result = self.responder(transport, {'get_task': action}).reply(
                'Leia', [], {'capabilities': ['get_task']})
        self.assertEqual(result, UNAVAILABLE)
        self.assertEqual(len(transport.requests), 3)
        action.assert_called_once()
        sleep.assert_called_once_with(0.25)
        self.assertIn('outcome=fallback reason=provider_stream_ended', logs.output[-1])

    @patch('backend.whatsapp_public_chat.time.sleep')
    def test_retry_rechecks_access(self, sleep):
        transport = FakeTransport(dict(text=''), dict(text='PRIVATE_RESPONSE'))
        access = Mock(side_effect=lambda *_: not sleep.called)
        with self.assertLogs('backend.whatsapp_public_chat', 'WARNING'):
            with self.assertRaises(PublicAccessDenied):
                self.responder(transport, authorize=access).reply('Oi', [], {})
        self.assertEqual(len(transport.requests), 1)

    def test_integration_shortcuts_only_in_private_operator_context(self):
        scope = ('00000000-0000-4000-8000-000000000001',
                 '00000000-0000-4000-8000-000000000002', 'default')
        context = dict(integration_scope=scope, role='admin', is_group=False)
        for extra, offered in (({}, True), ({'is_group': True}, False),
                               ({'role': 'visitor'}, False), ({'admin_mode': True}, False)):
            with self.subTest(extra=extra):
                transport = FakeTransport(dict(text='Olá.'))
                self.responder(transport).reply('Quero conectar minha agenda', [], {**context, **extra})
                prompt = transport.requests[0]['messages'][0]['content']
                prefix = f'#integrations/connect/{scope[0]}/{scope[1]}/'
                self.assertEqual(prefix + 'googlecalendar' in prompt, offered)
                self.assertEqual(prefix + 'clickup' in prompt, offered)
                self.assertNotIn('connect.composio.dev', prompt)

    def test_public_context_never_serializes_controller_or_native_history_fields(self):
        transport = FakeTransport(dict(text='Olá.'))
        context = dict(secret='PRIVATE_CONTEXT', role='admin', home='/private/home')
        history = [dict(role='system', content='PRIVATE_SYSTEM'),
                   dict(role='tool', content='PRIVATE_TOOL'),
                   dict(role='user', content='Anterior', media_urls=['PRIVATE_FILE'],
                        metadata=dict(token='PRIVATE_TOKEN'), tool_calls=['PRIVATE_CALL']),
                   dict(role='assistant', content='Anterior resposta')]
        result = self.responder(transport).reply('Oi', history, context)
        self.assertEqual(result, 'Olá.')
        request = json.dumps(transport.requests, ensure_ascii=False)
        self.assertNotIn('PRIVATE_', request)
        self.assertNotIn('/private/home', request)
        self.assertIn('Você é Steve', request)
        self.assertIn('Anterior resposta', request)
        self.assertEqual(transport.requests[0]['tools'], [])

    def test_default_deny_does_not_call_model(self):
        transport = FakeTransport(dict(text='Not reached'))
        with self.assertRaises(PublicAccessDenied):
            PublicResponder(transport).reply('Oi', [], {})
        self.assertEqual(transport.requests, [])

    def test_context_denial_precedes_public_template_loading(self):
        with patch('backend.whatsapp_public_chat.behavior_prompt') as baseline:
            with self.assertRaises(PublicAccessDenied):
                self.responder(FakeTransport(), authorize=lambda *_: False).reply('Oi', [], {})
            baseline.assert_not_called()

    def test_authorization_exception_is_sanitized(self):
        def deny(*_):
            raise RuntimeError('PRIVATE_AUTH_ERROR')
        with self.assertRaisesRegex(PublicAccessDenied, '^access_denied$'):
            self.responder(FakeTransport(), authorize=deny).reply('Oi', [], {})

    def test_revocation_while_model_runs_discards_output(self):
        transport = FakeTransport(dict(text='PRIVATE_RESULT'))
        def check(stage, _context):
            return stage != 'model_result'
        with self.assertRaises(PublicAccessDenied):
            self.responder(transport, authorize=check).reply('Oi', [], {})

    def test_capability_and_registered_callback_required(self):
        action = Mock(return_value={})
        for context in ({}, dict(capabilities={'get_task': 'true'}), dict(capabilities=['terminal'])):
            transport = FakeTransport(call('get_task', dict(task_id='selected')))
            result = self.responder(transport, {'get_task': action}).reply('Leia', [], context)
            self.assertEqual(result, UNAVAILABLE)
            self.assertEqual(transport.requests[0]['tools'], [])
        action.assert_not_called()
        with self.assertRaises(ValueError):
            self.responder(FakeTransport(), {'terminal': action})

    def test_selected_task_callback_sees_principal_but_model_does_not(self):
        action = Mock(return_value=dict(id='selected', title='Compartilhada'))
        transport = FakeTransport(call('get_task', dict(task_id='selected')), dict(text='Compartilhada.'))
        stages = []
        def check(stage, context):
            stages.append(stage)
            return True
        context = dict(capabilities={'get_task': True}, principal='PRIVATE_PRINCIPAL', selected_task_ids=['selected'])
        self.assertEqual(self.responder(transport, {'get_task': action}, check).reply('Leia', [], context), 'Compartilhada.')
        args, action_context = action.call_args.args
        self.assertEqual(args, dict(task_id='selected'))
        self.assertEqual(action_context['principal'], 'PRIVATE_PRINCIPAL')
        self.assertEqual(action_context['tool_call_id'], 'call_1')
        self.assertEqual(action_context['tool_name'], 'get_task')
        self.assertNotIn('PRIVATE_PRINCIPAL', json.dumps(transport.requests))
        self.assertIn('action', stages)
        self.assertIn('action_result', stages)
        self.assertEqual(stages[-1], 'response')

    def test_unknown_extra_arguments_and_empty_update_never_execute(self):
        for name, args in (('create_task', {'title': 'A', 'command': 'cat /private'}),
                           ('update_task', {'task_id': 'selected'}),
                           ('send_message', {'destination': 'group', 'text': ' '}),
                           ('get_task', {'task_id': ['wrong type']})):
            with self.subTest(name=name):
                action = Mock()
                transport = FakeTransport(call(name, args), dict(text='Não foi possível.'))
                self.responder(transport, {name: action}).reply('Pedido', [], {'capabilities': [name]})
                action.assert_not_called()
                self.assertIn(ACTION_FAILED, transport.requests[-1]['messages'][-1]['content'])

    def test_action_errors_do_not_leak(self):
        action = Mock(side_effect=RuntimeError('SECRET_TOKEN /home/private'))
        transport = FakeTransport(call('list_tasks'), dict(text='Indisponível.'))
        result = self.responder(transport, {'list_tasks': action}).reply('Liste', [], {'capabilities': ['list_tasks']})
        self.assertEqual(result, 'Indisponível.')
        self.assertNotIn('SECRET_TOKEN', json.dumps(transport.requests))

    def test_revocation_after_tool_result_blocks_next_inference(self):
        action = Mock(return_value=dict(title='PRIVATE_RESULT'))
        transport = FakeTransport(call('get_task', dict(task_id='selected')))
        def check(stage, context):
            return stage != 'action_result'
        with self.assertRaises(PublicAccessDenied):
            self.responder(transport, {'get_task': action}, check).reply('Leia', [], {'capabilities': ['get_task']})
        self.assertEqual(len(transport.requests), 1)
        action.assert_called_once()

    def test_revocation_between_two_actions_stops_second_action(self):
        action = Mock(return_value=dict(saved=True))
        response = call('create_task', dict(title='One'))
        response['tool_calls'] += call('create_task', dict(title='Two'), 'call_2')['tool_calls']
        transport = FakeTransport(response)
        def check(stage, context):
            return not (stage == 'action' and context['tool_call_id'] == 'call_2')
        with self.assertRaises(PublicAccessDenied):
            self.responder(transport, {'create_task': action}, check).reply('Crie', [], {'capabilities': ['create_task']})
        action.assert_called_once()

    def test_duplicate_tool_call_id_never_reexecutes(self):
        action = Mock(return_value=dict(saved=True))
        transport = FakeTransport(call('create_task', dict(title='One')), call('create_task', dict(title='One')))
        result = self.responder(transport, {'create_task': action}).reply('Crie', [], {'capabilities': ['create_task']})
        self.assertEqual(result, UNAVAILABLE)
        action.assert_called_once()

    def test_last_round_has_no_tools_and_never_executes_unrequested_call(self):
        action = Mock(return_value=dict(saved=True))
        transport = FakeTransport(*(call('create_task', dict(title='One'), f'call_{n}') for n in range(MAX_ROUNDS)))
        result = self.responder(transport, {'create_task': action}).reply('Crie', [], {'capabilities': ['create_task']})
        self.assertEqual(result, LIMIT_REACHED)
        self.assertEqual(action.call_count, 2)
        self.assertEqual(transport.requests[-1]['tools'], [])

    def test_oversized_tool_batch_executes_nothing(self):
        action = Mock()
        response = dict(text='', tool_calls=[call('list_tasks', call_id=f'call_{n}')['tool_calls'][0] for n in range(9)])
        result = self.responder(FakeTransport(response), {'list_tasks': action}).reply('Liste', [], {'capabilities': ['list_tasks']})
        self.assertEqual(result, LIMIT_REACHED)
        action.assert_not_called()

    def test_input_and_history_are_bounded(self):
        transport = FakeTransport(dict(text='OK'))
        history = [dict(role='user', content=str(n)) for n in range(100)]
        self.responder(transport).reply('Pedido', history, {})
        self.assertLessEqual(len(transport.requests[0]['messages']), MAX_HISTORY + 2)
        unused = FakeTransport()
        self.assertEqual(self.responder(unused).reply('X' * 12001, [], {}), UNAVAILABLE)
        self.assertEqual(unused.requests, [])

    def test_invalid_transport_response_or_secret_error_is_generic(self):
        for response in (RuntimeError('TOKEN_secret'), dict(text=['wrong']), dict(text='x' * 12001), None):
            self.assertEqual(self.responder(FakeTransport(response)).reply('Oi', [], {}), UNAVAILABLE)

    def test_context_cannot_supply_prompt_or_model_endpoint(self):
        transport = FakeTransport(dict(text='OK'))
        self.responder(transport).reply('Oi', [], dict(system_prompt='PRIVATE_OVERRIDE', base_url='http://private', model='PRIVATE_MODEL'))
        serialized = json.dumps(transport.requests)
        self.assertNotIn('PRIVATE_', serialized)
        self.assertNotIn('http://private', serialized)

    def test_delegation_schema_rejects_boolean_spoof_array_duplicates_and_unknown_fields(self):
        args = dict(person_id='00000000-0000-0000-0000-000000000001', role='member', enabled=True,
                    resources=['00000000-0000-0000-0000-000000000002'], can_create_tasks=False,
                    can_update_tasks=False, can_send=False, destinations=[])
        for changes in ({'enabled':1}, {'resources':['not-uuid']}, {'resources':args['resources'] * 2},
                        {'role':'admin'}, {'raw_jid':'5511999990000@s.whatsapp.net'}, {'destinations':'all'}):
            action = Mock()
            transport = FakeTransport(call('set_person_access', dict(args, **changes)), dict(text='Não permitido'))
            self.responder(transport, {'set_person_access':action}).reply('Altere', [], {'capabilities':['set_person_access']})
            action.assert_not_called()

    def test_delegation_applied_stops_model_loop_and_preserves_fresh_controller_context(self):
        args = dict(person_id='00000000-0000-0000-0000-000000000001', role='visitor', enabled=False,
                    resources=[], can_create_tasks=False, can_update_tasks=False, can_send=False, destinations=[])
        fresh = dict(epoch=2, person_id='trusted-admin')
        action = Mock(side_effect=DelegationApplied(fresh))
        transport = FakeTransport(call('set_person_access', args), dict(text='MUST_NOT_RUN'))
        with self.assertRaises(DelegationApplied) as caught:
            self.responder(transport, {'set_person_access':action}).reply('Revogue', [], {'capabilities':['set_person_access']})
        self.assertIs(caught.exception.context, fresh)
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(caught.exception.ack, 'As permissões desta pessoa foram atualizadas.')


class NativePublicTransportTests(unittest.TestCase):
    def setUp(self):
        self.http_client = Mock()
        self.http_factory = Mock(return_value=self.http_client)
        self.http_patch = patch.dict(sys.modules, {'httpx': SimpleNamespace(Client=self.http_factory)})
        self.http_patch.start()

    def tearDown(self):
        self.http_patch.stop()

    def runtime(self, provider='openai'):
        return dict(provider=provider, model='test-model', api_key='TEST_KEY',
                    base_url='https://api.openai.com/v1' if provider == 'openai' else 'https://chatgpt.com/backend-api/codex')

    @patch.dict(os.environ, {'DOERS_WHATSAPP_CODEX_REASONING_EFFORT': 'high'})
    def test_openai_sdk_receives_only_explicit_request_and_no_retry(self):
        client = Mock()
        client.responses.create.return_value = dict(status='completed', output=[
            dict(type='message', content=[dict(type='output_text', text='Resposta')])])
        factory = Mock(return_value=client)
        transport = NativePublicTransport('/isolated', runtime_loader=lambda _: self.runtime(), client_factory=factory)
        messages = [dict(role='system', content='PUBLIC'), dict(role='user', content='Oi')]
        self.assertEqual(transport.complete(messages=messages, tools=[]), dict(text='Resposta', tool_calls=[]))
        kwargs = client.responses.create.call_args.kwargs
        self.assertEqual(kwargs['instructions'], messages[0]['content'])
        self.assertEqual(kwargs['input'], messages[1:])
        self.assertNotIn('tools', kwargs)
        self.assertNotIn('reasoning', kwargs)
        self.assertFalse(kwargs['store'])
        self.assertEqual(factory.call_args.kwargs['max_retries'], 0)
        self.http_factory.assert_called_once_with(trust_env=False, follow_redirects=False, timeout=45)
        self.assertIs(factory.call_args.kwargs['http_client'], self.http_client)
        client.close.assert_called_once()
        self.http_client.close.assert_called_once()

    def test_transport_failure_sanitized_and_client_closed(self):
        client = Mock()
        client.responses.create.side_effect = RuntimeError('TOKEN_SECRET')
        transport = NativePublicTransport(runtime_loader=lambda _: self.runtime(), client_factory=lambda **_: client)
        with self.assertRaisesRegex(PublicChatUnavailable, '^public_provider_unavailable$'):
            transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])
        client.close.assert_called_once()

    def test_http_errors_are_classified_without_exposing_payload(self):
        for status, code, retry_after, reason, delay in (
                (401, None, None, 'provider_auth', None),
                (429, 'insufficient_quota', '1', 'provider_quota', None),
                (429, 'rate_limit_exceeded', '60', 'provider_rate_limit', None),
                (429, 'rate_limit_exceeded', '1', 'provider_rate_limit', 1),
                (503, None, None, 'provider_temporary_error', 0.5)):
            with self.subTest(status=status, code=code, retry_after=retry_after):
                error = RuntimeError('PRIVATE_PAYLOAD')
                error.status_code = status
                error.code = code
                error.response = SimpleNamespace(headers={'retry-after': retry_after})
                client = Mock()
                client.responses.create.side_effect = error
                transport = NativePublicTransport(runtime_loader=lambda _: self.runtime(), client_factory=lambda **_: client)
                with self.assertRaisesRegex(PublicChatUnavailable, '^public_provider_unavailable$') as caught:
                    transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])
                self.assertEqual((caught.exception.reason, caught.exception.retry_delay, caught.exception.status),
                                 (reason, delay, status))

    def test_codex_discards_partial_tool_call_when_stream_ends(self):
        transport, _, stream = self.codex([
            dict(type='response.output_item.done', item=dict(type='function_call', status='completed',
                 call_id='call_1', name='create_task', arguments='{}'))])
        headers = SimpleNamespace(codex_cloudflare_headers=lambda *a, **k: {})
        with patch.dict(sys.modules, {'agent.codex_headers': headers}):
            with self.assertRaises(PublicChatUnavailable) as caught:
                transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])
        self.assertEqual(caught.exception.reason, 'provider_stream_ended')
        self.assertTrue(stream.closed)

    def test_provider_refusal_is_not_retryable(self):
        client = Mock()
        client.responses.create.return_value = dict(status='completed', output=[
            dict(type='message', content=[dict(type='refusal', refusal='PRIVATE_PAYLOAD')])])
        transport = NativePublicTransport(runtime_loader=lambda _: self.runtime(), client_factory=lambda **_: client)
        with self.assertRaises(PublicChatUnavailable) as caught:
            transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])
        self.assertEqual(caught.exception.reason, 'model_refusal')
        self.assertIsNone(caught.exception.retry_delay)

    def test_unapproved_endpoint_never_constructs_client(self):
        factory = Mock()
        runtime = dict(self.runtime(), base_url='https://api.openai.com.attacker.test/v1')
        with self.assertRaises(PublicChatUnavailable):
            NativePublicTransport(runtime_loader=lambda _: runtime, client_factory=factory).complete(messages=[], tools=[])
        factory.assert_not_called()

    def test_incomplete_openai_response_is_never_delivered(self):
        client = Mock()
        client.responses.create.return_value = dict(status='incomplete', output=[
            dict(type='message', content=[dict(type='output_text', text='partial')])])
        with self.assertRaises(PublicChatUnavailable):
            NativePublicTransport(runtime_loader=lambda _: self.runtime(), client_factory=lambda **_: client).complete(
                messages=[dict(role='system', content='PUBLIC')], tools=[])

    def codex(self, events):
        class Stream:
            def __init__(self, entries):
                self.entries, self.closed = entries, False
            def __iter__(self):
                return iter(self.entries)
            def close(self):
                self.closed = True
        stream = Stream(events)
        client = Mock()
        client.responses.create.return_value = stream
        transport = NativePublicTransport(runtime_loader=lambda _: self.runtime('openai-codex'), client_factory=lambda **_: client)
        return transport, client, stream

    @patch.dict(os.environ, {'DOERS_WHATSAPP_CODEX_REASONING_EFFORT': ''})
    def test_codex_collects_done_items_when_completed_output_is_null(self):
        transport, client, stream = self.codex([
            dict(type='response.output_item.done', item=dict(type='message', status='completed',
                 content=[dict(type='output_text', text='Resposta OAuth')])),
            dict(type='response.completed', response=dict(status='completed', output=None))])
        headers = SimpleNamespace(codex_cloudflare_headers=lambda *a, **k: {'originator': 'hermes-agent'})
        with patch.dict(sys.modules, {'agent.codex_headers': headers}):
            result = transport.complete(messages=[dict(role='system', content='PUBLIC'), dict(role='user', content='Oi')], tools=[])
        self.assertEqual(result['text'], 'Resposta OAuth')
        kwargs = client.responses.create.call_args.kwargs
        self.assertFalse(kwargs['store'])
        self.assertTrue(kwargs['stream'])
        self.assertNotIn('max_output_tokens', kwargs)
        self.assertNotIn('reasoning', kwargs)
        self.assertNotIn('previous_response_id', kwargs)
        self.assertEqual(kwargs['instructions'], 'PUBLIC')
        self.assertTrue(stream.closed)

    @patch.dict(os.environ, {'DOERS_WHATSAPP_CODEX_REASONING_EFFORT': 'high'})
    def test_codex_uses_configured_reasoning_effort(self):
        transport, client, _ = self.codex([
            dict(type='response.completed', response=dict(status='completed', output=[]))])
        headers = SimpleNamespace(codex_cloudflare_headers=lambda *a, **k: {})
        with patch.dict(sys.modules, {'agent.codex_headers': headers}):
            transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])
        self.assertEqual(client.responses.create.call_args.kwargs['reasoning'], {'effort': 'high'})

    def test_codex_tool_roundtrip_encodes_function_outputs(self):
        transport, client, stream = self.codex([
            dict(type='response.output_item.done', item=dict(type='function_call', call_id='call_2', name='get_task', arguments='{"task_id":"one"}')),
            dict(type='response.completed', response=dict(status='completed', output=None))])
        messages = [dict(role='system', content='PUBLIC'), dict(role='assistant', content=None,
                    tool_calls=[dict(id='call_1', function=dict(name='list_tasks', arguments='{}'))]),
                    dict(role='tool', tool_call_id='call_1', content='[]')]
        headers = SimpleNamespace(codex_cloudflare_headers=lambda *a, **k: {})
        with patch.dict(sys.modules, {'agent.codex_headers': headers}):
            result = transport.complete(messages=messages, tools=[])
        self.assertEqual(result['tool_calls'][0]['id'], 'call_2')
        wire = client.responses.create.call_args.kwargs['input']
        self.assertEqual(wire[0]['type'], 'function_call')
        self.assertEqual(wire[1], dict(type='function_call_output', call_id='call_1', output='[]'))

    def test_codex_partial_response_fails_closed(self):
        transport, client, stream = self.codex([dict(type='response.incomplete', response=dict(output_text='private partial'))])
        headers = SimpleNamespace(codex_cloudflare_headers=lambda *a, **k: {})
        with patch.dict(sys.modules, {'agent.codex_headers': headers}):
            with self.assertRaises(PublicChatUnavailable):
                transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])
        self.assertTrue(stream.closed)

    def test_native_runtime_rejects_named_profile_before_reading_config(self):
        config = Mock()
        constants = SimpleNamespace(get_hermes_home=lambda: Path('/tenant/root'), get_default_hermes_root=lambda: Path('/tenant/root'))
        with patch.dict(sys.modules, {'hermes_constants': constants, 'hermes_cli': SimpleNamespace(config=config)}), \
                patch.dict(os.environ, {'HERMES_HOME': '/tenant/root/profiles/other'}):
            with self.assertRaises(PublicChatUnavailable):
                _native_runtime('/tenant/root/profiles/other')
        config.read_raw_config_readonly.assert_not_called()

    def test_native_runtime_requires_disabled_external_login_adoption(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            config = SimpleNamespace(read_raw_config_readonly=lambda: dict(model=dict(provider='openai-codex', default='test-model')))
            constants = SimpleNamespace(get_hermes_home=lambda: home, get_default_hermes_root=lambda: home)
            resolver = Mock()
            modules = {'hermes_constants': constants, 'hermes_cli': SimpleNamespace(config=config),
                       'hermes_cli.auth_codex': SimpleNamespace(resolve_codex_runtime_credentials=resolver)}
            with patch.dict(sys.modules, modules), patch.dict(os.environ, {'HERMES_HOME': str(home)}):
                with self.assertRaises(PublicChatUnavailable):
                    _native_runtime(str(home))
            resolver.assert_not_called()

    def test_native_runtime_uses_only_explicit_own_provider_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            config = SimpleNamespace(read_raw_config_readonly=lambda: dict(
                model=dict(provider='openai-codex', default='selected-model'),
                auth=dict(adopt_external_logins=False),
                fallback_providers=['unrelated-provider']))
            constants = SimpleNamespace(get_hermes_home=lambda: home, get_default_hermes_root=lambda: home)
            resolver = Mock(return_value=self.runtime('openai-codex'))
            modules = {'hermes_constants': constants, 'hermes_cli': SimpleNamespace(config=config),
                       'hermes_cli.auth_codex': SimpleNamespace(resolve_codex_runtime_credentials=resolver)}
            with patch.dict(sys.modules, modules), patch.dict(os.environ, {'HERMES_HOME': str(home)}):
                runtime = _native_runtime(str(home))
            resolver.assert_called_once_with()
            self.assertEqual(runtime['provider'], 'openai-codex')
            self.assertEqual(runtime['model'], 'selected-model')
            self.assertNotIn('fallback_providers', runtime)

    def test_incomplete_function_call_is_never_exposed_to_dispatch(self):
        client = Mock()
        client.responses.create.return_value = dict(status='completed', output=[
            dict(type='function_call', status='incomplete', call_id='bad', name='create_task', arguments='{}')])
        transport = NativePublicTransport(runtime_loader=lambda _: self.runtime(), client_factory=lambda **_: client)
        with self.assertRaises(PublicChatUnavailable):
            transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])

    def test_sdk_optional_function_call_status_accepts_completed_envelope(self):
        client = Mock()
        client.responses.create.return_value = SimpleNamespace(status='completed', output=[
            SimpleNamespace(type='function_call', status=None, call_id='one', name='list_tasks', arguments='{}')])
        transport = NativePublicTransport(runtime_loader=lambda _: self.runtime(), client_factory=lambda **_: client)
        result = transport.complete(messages=[dict(role='system', content='PUBLIC')], tools=[])
        self.assertEqual(result['tool_calls'], [dict(id='one', name='list_tasks', arguments='{}')])

    def test_native_runtime_missing_model_uses_only_selected_provider_default(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            config = SimpleNamespace(read_raw_config_readonly=lambda: dict(
                model=dict(provider='openai-codex'), auth=dict(adopt_external_logins=False)))
            constants = SimpleNamespace(get_hermes_home=lambda: home, get_default_hermes_root=lambda: home)
            resolver = Mock(return_value=self.runtime('openai-codex'))
            selected_default = Mock(return_value='native-selected-default')
            modules = {'hermes_constants': constants, 'hermes_cli': SimpleNamespace(config=config),
                       'hermes_cli.models': SimpleNamespace(get_default_model_for_provider=selected_default),
                       'hermes_cli.auth_codex': SimpleNamespace(resolve_codex_runtime_credentials=resolver)}
            with patch.dict(sys.modules, modules), patch.dict(os.environ, {'HERMES_HOME': str(home)}):
                runtime = _native_runtime(str(home))
            selected_default.assert_called_once_with('openai-codex')
            self.assertEqual(runtime['model'], 'native-selected-default')
            self.assertEqual(runtime['provider'], 'openai-codex')


if __name__ == '__main__':
    unittest.main()
