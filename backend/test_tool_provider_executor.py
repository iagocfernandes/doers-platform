from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock
from uuid import uuid4

from backend.tool_providers.base import (
    Comment, Message, Page, ProviderConflict, ProviderContext, ProviderNotConnected,
    ProviderPermissionDenied, ProviderUnavailable, Task, TaskDraft, ToolPreference,
)
from backend.tool_providers.executor import InvalidOperation, ProviderExecutor
from backend.tool_providers.journal import OperationJournal
from backend.tool_providers.registry import ProviderRegistry


class ProviderExecutorTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / 'provider.sqlite'
        self.ctx = ProviderContext(str(uuid4()), str(uuid4()), 'operator', str(uuid4()), 'marketing')
        self.choices = {kind: ToolPreference(self.ctx.organization_id, kind)
                        for kind in ('tasks', 'communication')}
        self.tasks, self.chat, self.notion = (Mock(provider_id=provider) for provider in ('doers', 'doers', 'notion'))
        self.authorize = Mock(return_value=True)
        self.registry = ProviderRegistry({
            ('tasks', 'doers'): self.tasks, ('communication', 'doers'): self.chat, ('tasks', 'notion'): self.notion,
        }, authorize_connection=self.authorize)
        self.read = Mock(side_effect=lambda ctx, kind: self.choices[kind])
        self.executor = ProviderExecutor(self.registry, self.read, OperationJournal(self.database))

    def test_each_operation_uses_the_contract_types_and_parameters(self):
        task = Task('task_1', 'Rascunho', 2, raw_ref={'token': 'private'})
        comment = Comment('comment_1', 'Olá')
        message = Message('message_1', 'Olá', raw_ref='private')
        key = {'idempotency_key': str(uuid4())}
        cases = [
            ('tasks', 'list_projects', {'cursor': 'next', 'limit': 25}, Page([{'id': 'p', 'raw_ref': 'private'}], 'page_2')),
            ('tasks', 'list_tasks', {'project_id': 'p', 'query': 'Olá', 'filters': {'status': ['doing']}}, Page([task])),
            ('tasks', 'get_task', {'task_id': 'task_1'}, task),
            ('tasks', 'create_task', {'draft': {'title': 'Rascunho', 'description': None}, **key}, task),
            ('tasks', 'update_task', {'task_id': 'task_1', 'patch': {'title': 'Rascunho'}, 'expected_revision': 1, **key}, task),
            ('tasks', 'comment_task', {'task_id': 'task_1', 'text': 'Olá', 'mentions': ['mate'], **key}, comment),
            ('chat', 'list_channels', {'cursor': 'next', 'limit': 80}, Page([{'id': 'team'}])),
            ('chat', 'read_messages', {'channel_id': 'team', 'thread_id': 'parent', 'cursor': 'next'}, Page([message])),
            ('chat', 'post_message', {'channel_id': 'team', 'thread_id': 'parent', 'text': 'Olá', 'mentions': ['mate'], **key}, message),
            ('chat', 'react', {'channel_id': 'team', 'message_id': 'message_1', 'emoji': '👍', **key}, None),
            ('chat', 'search_messages', {'query': 'Olá', 'cursor': 'next'}, Page([message], 'page_2')),
        ]
        for area, operation, arguments, value in cases:
            name = f'doers_{area}_{operation}'
            with self.subTest(name=name):
                method = getattr(self.tasks if area == 'tasks' else self.chat, operation)
                method.return_value = value
                arguments = dict(arguments)
                if 'idempotency_key' in arguments:
                    arguments['idempotency_key'] = str(uuid4())
                result = self.executor.execute(self.ctx, name, arguments)
                self.assertIn('result', result)
                self.assertNotIn('raw_ref', str(result))
                self.assertNotIn('private', str(result))
                forwarded = dict(arguments)
                if 'draft' in forwarded:
                    forwarded['draft'] = TaskDraft(**forwarded['draft'])
                if 'idempotency_key' in forwarded:
                    scoped_key = method.call_args.kwargs['idempotency_key']
                    self.assertNotEqual(scoped_key, forwarded['idempotency_key'])
                    forwarded['idempotency_key'] = scoped_key
                method.assert_called_once_with(self.ctx, **forwarded)
        self.assertEqual(set(self.executor.tool_names(self.ctx)),
                         {f'doers_{area}_{operation}' for area, operation, _, _ in cases})

    def test_registry_rechecks_external_authorization_for_the_exact_profile_on_every_call(self):
        pref = ToolPreference(self.ctx.organization_id, 'tasks', 'notion', connection_ref=str(uuid4()),
                              verified_at='2026-12-09T00:00:00Z')
        self.choices['tasks'] = pref
        self.notion.get_task.return_value = Task('task', 'External', 'rev')
        self.authorize.side_effect = lambda ctx, preference: ctx == self.ctx and preference == pref
        self.assertEqual(self.executor.execute(self.ctx, 'doers_tasks_get_task', {'task_id': 'task'})['result']['title'],
                         'External')
        for ctx in (replace(self.ctx, profile_id='default'), replace(self.ctx, actor_id=str(uuid4())),
                    replace(self.ctx, agent_id=str(uuid4()))):
            with self.subTest(ctx=ctx):
                with self.assertRaises(ProviderPermissionDenied):
                    self.executor.execute(ctx, 'doers_tasks_get_task', {'task_id': 'task'})
                self.authorize.assert_called_with(ctx, pref)
        with self.assertRaises(ProviderUnavailable):
            self.executor.execute(replace(self.ctx, organization_id=str(uuid4())), 'doers_tasks_get_task', {'task_id': 'task'})
        with self.assertRaises(ProviderPermissionDenied):
            self.registry.resolve(replace(self.ctx, agent_id=None, profile_id=None), pref)
        self.assertEqual(self.authorize.call_count, 4)
        self.notion.get_task.assert_called_once_with(self.ctx, task_id='task')
        self.assertFalse(self.tasks.mock_calls)

    def test_pending_unavailable_and_revoked_preferences_never_fall_back(self):
        self.choices['tasks'] = replace(self.choices['tasks'], provider='notion')
        with self.assertRaises(ProviderNotConnected):
            self.executor.execute(self.ctx, 'doers_tasks_get_task', {'task_id': 'task'})
        self.authorize.assert_not_called()
        self.choices['tasks'] = replace(self.choices['tasks'], connection_ref=str(uuid4()),
                                        verified_at='2026-12-09T00:00:00Z')
        self.authorize.return_value = False
        with self.assertRaises(ProviderPermissionDenied):
            self.executor.execute(self.ctx, 'doers_tasks_get_task', {'task_id': 'task'})
        self.read.side_effect = ProviderUnavailable('serviço indisponível')
        with self.assertRaises(ProviderUnavailable):
            self.executor.execute(self.ctx, 'doers_tasks_get_task', {'task_id': 'task'})
        self.assertFalse(self.tasks.mock_calls or self.notion.mock_calls)

    def test_role_and_malformed_arguments_are_rejected_before_preference_or_adapter(self):
        viewer = replace(self.ctx, role='viewer')
        self.assertIn('doers_tasks_get_task', self.executor.tool_names(viewer))
        self.assertNotIn('doers_tasks_update_task', self.executor.tool_names(viewer))
        self.read.reset_mock()
        args = {'task_id': 't', 'patch': {'title': 'Novo'}, 'idempotency_key': str(uuid4())}
        with self.assertRaises(ProviderPermissionDenied):
            self.executor.execute(viewer, 'doers_tasks_update_task', args | {'expected_revision': 1})
        for malformed in (args, args | {'expected_revision': True},
                          args | {'expected_revision': 1, 'idempotency_key': 'wrong'},
                          args | {'expected_revision': 'r', 'actor_id': self.ctx.actor_id},
                          args | {'expected_revision': 'r', 'patch': {'profile_id': 'default'}}):
            with self.assertRaises(InvalidOperation):
                self.executor.execute(self.ctx, 'doers_tasks_update_task', malformed)
        self.read.assert_not_called()
        self.assertFalse(self.tasks.mock_calls)

    def test_replay_and_collision_survive_restart_with_the_full_actor_scope(self):
        args = {'draft': {'title': 'Texto confidencial'}, 'idempotency_key': str(uuid4())}
        name = 'doers_tasks_create_task'
        self.tasks.create_task.return_value = Task('task', 'Texto confidencial', 1)
        result = self.executor.execute(self.ctx, name, args)
        restarted = ProviderExecutor(self.registry, self.read, OperationJournal(self.database))
        self.assertEqual(restarted.execute(self.ctx, name, args), result)
        with self.assertRaises(ProviderConflict):
            restarted.execute(self.ctx, name, args | {'draft': {'title': 'Outra tarefa'}})
        with self.assertRaises(ProviderConflict):
            restarted.execute(self.ctx, 'doers_chat_post_message',
                              {'channel_id': 'c', 'text': 'Confidencial', 'idempotency_key': args['idempotency_key']})
        other_profile = replace(self.ctx, profile_id='default')
        self.assertEqual(restarted.execute(other_profile, name, args), result)
        sent = self.tasks.create_task.call_args_list
        self.assertEqual([call.args[0] for call in sent], [self.ctx, other_profile])
        self.assertNotEqual(sent[0].kwargs['idempotency_key'], sent[1].kwargs['idempotency_key'])
        self.chat.post_message.assert_not_called()
        with sqlite3.connect(self.database) as db:
            audit = db.execute('SELECT organization,agent,profile,actor,role,operation,provider,outcome FROM tool_provider_audit').fetchall()
        identity = (self.ctx.organization_id, self.ctx.agent_id, self.ctx.profile_id, self.ctx.actor_id, self.ctx.role)
        self.assertEqual(audit[:3], [(*identity, name, 'doers', status) for status in ('complete', 'complete', 'conflict')])
        self.assertNotIn('confidencial', str(audit).lower())

    def test_external_adapter_receives_validated_preference_and_revocation_blocks_replay(self):
        pref = replace(self.choices['tasks'], provider='notion', connection_ref=str(uuid4()),
                       verified_at='2026-12-09T00:00:00Z')
        self.choices['tasks'] = pref
        factory = Mock(return_value=self.notion)
        self.executor.registry = ProviderRegistry({('tasks', 'doers'): self.tasks}, authorize_connection=self.authorize,
                                                  external_adapters={('tasks', 'notion'): factory})
        self.notion.create_task.return_value = Task('external', 'Título', 'rev')
        args = {'draft': {'title': 'Título'}, 'idempotency_key': str(uuid4())}
        self.executor.execute(self.ctx, 'doers_tasks_create_task', args)
        factory.assert_called_once_with(self.ctx, pref)
        self.authorize.return_value = False
        with self.assertRaises(ProviderPermissionDenied):
            self.executor.execute(self.ctx, 'doers_tasks_create_task', args)
        self.authorize.return_value = True
        self.choices['tasks'] = replace(pref, connection_ref=str(uuid4()))
        with self.assertRaises(ProviderConflict):
            self.executor.execute(self.ctx, 'doers_tasks_create_task', args)
        self.assertEqual(self.notion.create_task.call_count, 1)
        self.assertFalse(self.tasks.mock_calls)

    def test_update_delegates_cas_and_replays_the_rejection_without_another_attempt(self):
        state = Task('task', 'Original', 5)

        def update(ctx, task_id, patch, *, expected_revision, idempotency_key):
            nonlocal state
            if expected_revision != state.revision:
                raise ProviderConflict('stale_revision')
            state = replace(state, title=patch['title'], revision=state.revision + 1)
            return state

        self.tasks.update_task.side_effect = update
        args = {'task_id': 'task', 'patch': {'title': 'Atividade'}, 'expected_revision': 4, 'idempotency_key': str(uuid4())}
        for _ in range(2):
            with self.assertRaises(ProviderConflict):
                self.executor.execute(self.ctx, 'doers_tasks_update_task', args)
        self.assertEqual(self.tasks.update_task.call_count, 1)
        result = self.executor.execute(self.ctx, 'doers_tasks_update_task',
                                       args | {'expected_revision': 5, 'idempotency_key': str(uuid4())})
        self.assertEqual((result['result']['revision'], state.title), (6, 'Atividade'))

    def test_concurrent_retry_never_redispatches_and_lost_confirmation_remains_pending(self):
        entered, finish = Event(), Event()

        def apply(*args, **kwargs):
            entered.set()
            if not finish.wait(5):
                raise AssertionError('test synchronization failed')
            raise ProviderUnavailable('lost confirmation')

        self.chat.react.side_effect = apply
        name = 'doers_chat_react'
        arguments = {'channel_id': 'c', 'message_id': 'm', 'emoji': '👍', 'idempotency_key': str(uuid4())}
        with ThreadPoolExecutor() as pool:
            first = pool.submit(self.executor.execute, self.ctx, name, arguments)
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaises(ProviderUnavailable):
                    self.executor.execute(self.ctx, name, arguments)
            finally:
                finish.set()
            with self.assertRaises(ProviderUnavailable):
                first.result(timeout=5)
        restarted = ProviderExecutor(self.registry, self.read, OperationJournal(self.database))
        with self.assertRaises(ProviderUnavailable):
            restarted.execute(self.ctx, name, arguments)
        self.assertEqual(self.chat.react.call_count, 1)
