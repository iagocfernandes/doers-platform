"""Model selection tests use isolated fixtures; no provider authentication or inference."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from backend import provider_native_worker as worker
from backend import test_office_actions as office_fixture
from backend import test_office_provider as office_provider_fixture
from backend import test_provider_service as provider_fixture
from backend import test_platform as platform_fixture
from backend.app import create_app
from backend.broker import executed_model
from backend.office_actions import OfficeActions
from backend.office_provider_service import OfficeProviderBroker, OfficeProviderClient
from backend.operations import BrokerError, OperationClient
from backend.provider_native import NativeProviderAdapter
from backend.provider_service import ProviderError, safe_models
from backend.test_platform import ORG_A, AGENT_A, USER_A, ORG_B, AGENT_B, USER_B


class NativeModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.cfg = {'model': {'provider': 'openai', 'default': 'before', 'base_url': 'preserve'},
                    'fallback_providers': ['preserve'], 'auth': {'adopt_external_logins': False},
                    'tools': {'preserve': True}}
        self.config = Mock()
        self.config.read_raw_config_readonly.side_effect = lambda: json.loads(json.dumps(self.cfg))
        self.config.load_env.return_value = {'OPENAI_API_KEY': 'PRIVATE_API_KEY'}
        self.config.get_config_path.return_value = self.home / 'config.yaml'
        self.auth, self.events = Mock(), []

    def tearDown(self):
        self.temp.cleanup()

    def execute(self, action, **kwargs):
        return worker.execute({'action': action, **kwargs}, self.home, self.auth, self.config, Mock(),
                              self.events.append, lambda: True, office_profile='ana')

    def test_two_tabs_same_provider(self):
        self.config.atomic_config_replace.side_effect = lambda _, cfg: self.cfg.update(cfg)
        with patch.object(worker, '_get_json', return_value={'data': [{'id': 'after'}, {'id': 'before'}]}):
            self.execute('models')
            snapshot = self.events[-1]
            self.assertIn('revision', snapshot)
            self.execute('model', model='after', revision=snapshot['revision'], operation_id=uuid4().hex)
            with self.assertRaises(worker.WorkerError) as error:
                self.execute('model', model='before', revision=snapshot['revision'], operation_id=uuid4().hex)
            self.assertEqual(error.exception.code, 'model_conflict')
            self.config.atomic_config_replace.assert_called_once()
            self.assertEqual(self.cfg['model']['default'], 'after')

    def test_default_changes_only_model_after_guarded_commit(self):
        with patch.object(worker, '_get_json', return_value={'data': [{'id': 'after', 'api_key': 'PRIVATE'}]}) as fetch:
            self.execute('model', model='after', revision=worker.revision(self.home, self.cfg), operation_id='a' * 32)
        saved = self.config.atomic_config_replace.call_args.args[1]
        self.assertEqual(saved, self.cfg | {'doers_model_generation': 'a' * 32, 'model': self.cfg['model'] | {'default': 'after'}})
        self.assertEqual([row['event'] for row in self.events], ['ready', 'result'])
        self.config.save_env_value_secure.assert_not_called()
        self.auth._update_config_for_provider.assert_not_called()
        self.auth._save_codex_tokens.assert_not_called()
        self.assertEqual(fetch.call_args.args, ('https://api.openai.com/v1/models', 'PRIVATE_API_KEY'))
        self.assertNotIn('PRIVATE', json.dumps(self.events))

    def test_unavailable_or_cancelled_model_does_not_write(self):
        with patch.object(worker, '_get_json', return_value={'data': [{'id': 'after'}]}):
            with self.assertRaises(worker.WorkerError):
                self.execute('model', model='unknown', revision=worker.revision(self.home, self.cfg), operation_id='b' * 32)
            worker.execute({'action': 'model', 'model': 'after', 'revision': worker.revision(self.home, self.cfg), 'operation_id': 'b' * 32}, self.home, self.auth, self.config, Mock(),
                           self.events.append, lambda: False)
        self.config.atomic_config_replace.assert_not_called()

    def test_codex_catalog_uses_only_own_token_and_native_catalog(self):
        self.cfg['model']['provider'] = 'openai-codex'
        self.auth.DEFAULT_CODEX_BASE_URL = 'https://chatgpt.com/backend-api/codex'
        self.auth._codex_access_token_is_expiring.return_value = False
        (self.home / 'auth.json').write_text(json.dumps({'providers': {'openai-codex': {
            'tokens': {'access_token': 'PRIVATE_OWN_ACCESS', 'refresh_token': 'PRIVATE_OWN_REFRESH'}}}}))
        catalog = Mock(return_value=['native-choice'])
        with patch.dict(sys.modules, {'hermes_cli': types.ModuleType('hermes_cli'),
                'hermes_cli.codex_models': types.SimpleNamespace(_fetch_models_from_api=catalog)}):
            self.execute('models')
        catalog.assert_called_once_with(access_token='PRIVATE_OWN_ACCESS', base_url=self.auth.DEFAULT_CODEX_BASE_URL)
        self.auth.resolve_codex_runtime_credentials.assert_not_called()
        self.assertEqual(self.events[0]['models'], [{'id': 'native-choice', 'name': 'native-choice'}])
        self.assertNotIn('PRIVATE', json.dumps(self.events))
        catalog.return_value = []
        with patch.dict(sys.modules, {'hermes_cli': types.ModuleType('hermes_cli'),
                'hermes_cli.codex_models': types.SimpleNamespace(_fetch_models_from_api=catalog)}):
            with self.assertRaises(worker.WorkerError) as caught:
                self.execute('models')
        self.assertEqual(caught.exception.code, 'catalog_unavailable')

    def test_inherited_profile_cannot_list_using_root_auth(self):
        self.config.load_env.return_value = {}
        with patch.object(worker, '_get_json') as fetch:
            with self.assertRaises(worker.WorkerError):
                self.execute('models')
        fetch.assert_not_called()
        self.config.atomic_config_replace.assert_not_called()

    def test_catalog_projection_rejects_malformed_and_discards_extras(self):
        self.assertEqual(safe_models([{'id': 'valid', 'name': 'PRIVATE', 'key': 'PRIVATE'}]), [{'id': 'valid', 'name': 'valid'}])
        for value in ([], [{'id': '../invalid?'}], [{'id': 'a'}, {'id': 'a'}], [{'id': 'private\nvalue'}]):
            with self.assertRaises(ValueError):
                safe_models(value)
        result = NativeProviderAdapter._result({'event': 'result', 'provider': 'openai', 'method': 'api_key',
                'status': 'configured', 'model': 'valid', 'models': [{'id': 'valid', 'extra': 'PRIVATE'}]})
        self.assertNotIn('PRIVATE', json.dumps(result))


class ModelNative:
    def __init__(self):
        self.values, self.commits = {}, []

    def status(self, binding):
        return {'provider': 'openai', 'method': 'api_key', 'status': 'configured',
                'model': self.values.get(binding['hermes_home'], 'before')}

    exclusive_model_writer = True

    def models(self, binding):
        return dict(self.status(binding), models=[{'id': 'after', 'extra': 'PRIVATE'}, {'id': 'before'}],
                    revision=getattr(self, 'proof', {}).get('revision', 'a' * 64))

    def set_model(self, binding, model, activation_lock, *, revision, operation_id):
        if model not in ('after', 'before'):
            raise ProviderError('model_unavailable', 400)
        with activation_lock:
            self.values[binding['hermes_home']] = model
            self.commits.append(binding['hermes_home'])
            self.proof = dict(self.status(binding), revision=uuid4().hex * 2, operation_id=operation_id)
            return self.proof

    def model_proof(self, binding):
        return self.proof


class ProfileModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        for pid in ('ana', 'bia'):
            (self.root / 'profiles' / pid).mkdir(parents=True)
        self.audit = self.root / 'audit'
        self.audit.mkdir()
        self.native, self.gateway = ModelNative(), provider_fixture.MemoryGateway()
        self.allowed = {'ana', 'bia', 'default'}
        self.broker = self.make_broker(False)

    def make_broker(self, policy):
        return OfficeProviderBroker([dict(organization_id=ORG_A, agent_id=AGENT_A,
            hermes_home=str(self.root), allow_provider_changes=True, provider_subscription_only=policy)], self.audit,
            lambda *args: self.allowed, native=self.native, gateway=self.gateway)

    def tearDown(self):
        self.broker.close()
        self.temp.cleanup()

    def request(self, operation, profile='ana', **kwargs):
        return self.broker.request(operation, ORG_A, AGENT_A, actor_id=USER_A,
                                   requester_token='token-a', profile_id=profile, **kwargs)

    def test_lost_reply_and_historical_read(self):
        rev = self.request('models').get('revision')
        self.assertTrue(rev)
        body = dict(model='after', revision=rev, idempotency_key=str(uuid4()))
        save = self.native.set_model

        def crash(*args, **kwargs):
            save(*args, **kwargs)
            raise TimeoutError()

        with patch.object(self.native, 'set_model', crash), self.assertRaises(ProviderError):
            self.request('model', body=body)
        self.broker.close()
        self.broker = self.make_broker(False)
        receipt = self.request('model_change', idempotency_key=body['idempotency_key'])
        self.assertEqual(receipt['previous_revision'], rev)
        self.assertEqual(receipt['status'], 'saved')
        self.request('model', body=dict(model='before', revision=receipt['revision'], idempotency_key=str(uuid4())))
        self.assertEqual(self.request('model', body=body), receipt)
        self.assertEqual(len(self.native.commits), 2)

    def test_legacy_rows_block_only_model_writes(self):
        self.broker.close()
        self.broker = self.make_broker(False)
        child = self.broker._child((ORG_A, AGENT_A), 'ana')
        child.audit.execute('INSERT INTO provider_model_changes VALUES (?,?)', (str(uuid4()), 'legacy'))
        self.assertFalse(self.request('models')['capabilities']['models'])
        self.assertFalse(child._blocked((ORG_A, AGENT_A), legacy=False))
        with self.assertRaises(ProviderError) as caught:
            self.request('model', body=dict(model='after', revision='a' * 64, idempotency_key=str(uuid4())))
        self.assertEqual(caught.exception.code, 'model_pending')
        self.assertEqual(self.native.commits, [])
        journal = self.audit / 'model-operations.sqlite3'
        journal.chmod(0o644)
        self.broker.close()
        self.broker = self.make_broker(False)
        self.broker._child((ORG_A, AGENT_A), 'bia')
        self.assertEqual(journal.stat().st_mode & 0o777, 0o600)

    def test_refusal_before_commit_and_lost_generation_are_not_applied(self):
        rev = self.request('models')['revision']
        original = self.native.set_model

        def refuse(binding, model, activation_lock, **kwargs):
            self.gateway.revoked = True
            return original(binding, model, activation_lock, **kwargs)

        body = dict(model='after', revision=rev, idempotency_key=str(uuid4()))
        with patch.object(self.native, 'set_model', refuse), self.assertRaises(ProviderError):
            self.request('model', body=body)
        self.gateway.revoked = False
        self.assertTrue(self.request('models')['capabilities']['models'])
        with self.assertRaises(ProviderError) as caught:
            self.request('model_change', idempotency_key=body['idempotency_key'])
        self.assertEqual(caught.exception.status, 404)
        body = dict(body, idempotency_key=str(uuid4()))

        def die(binding, model, activation_lock, **kwargs):
            with activation_lock:
                pass
            self.native.proof = dict(self.native.status(binding), revision='c' * 64, operation_id='d' * 32)
            raise TimeoutError()

        with patch.object(self.native, 'set_model', die), self.assertRaises(ProviderError):
            self.request('model', body=body)
        self.assertFalse(self.request('models')['capabilities']['models'])
        with self.assertRaises(ProviderError) as caught:
            self.request('model_change', idempotency_key=body['idempotency_key'])
        self.assertEqual(caught.exception.code, 'model_not_applied')
        self.assertTrue(self.request('models')['capabilities']['models'])
        self.assertEqual(self.native.commits, [])

    def test_demoted_before_model_save(self):
        self.broker.close()
        self.broker = self.make_broker(True)
        original = self.native.set_model
        def demote(*args, **kwargs):
            self.gateway.role = 'operator'
            return original(*args, **kwargs)
        self.native.set_model = demote
        body = dict(model='after', revision='a' * 64, idempotency_key=str(uuid4()))
        with self.assertRaises(ProviderError) as caught:
            self.request('v2_model', body=body)
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(self.native.commits, [])
        self.assertEqual(self.gateway.role, 'operator')
        self.assertFalse(any(self.request('models')['capabilities'].values()))
        self.native.set_model = original
        with self.assertRaises(ProviderError):
            self.request('v2_model', body=body)
        self.gateway.role = 'owner'
        with self.assertRaises(ProviderError):
            self.request('v2_model', body=body)
        self.request('v2_model', body=body | dict(idempotency_key=str(uuid4())))
        self.assertEqual(self.native.commits, [str(self.root / 'profiles' / 'ana')])
        self.assertEqual(self.request('snapshot', 'default')['connection']['model'], 'before')

    def test_profile_default_isolated_and_idempotent_across_restart(self):
        self.gateway.role = 'operator'
        body = {'model': 'after', 'revision': 'a' * 64, 'idempotency_key': str(uuid4())}
        result = self.request('model', body=body)
        self.assertEqual(result['profile_id'], 'ana')
        self.assertEqual(result['model'], 'after')
        self.assertEqual(result['status'], 'saved')
        self.assertTrue(self.request('models')['capabilities']['models'])
        self.assertEqual(self.request('snapshot', 'bia')['connection']['model'], 'before')
        self.assertEqual(self.request('snapshot', 'default')['connection']['model'], 'before')
        self.request('model', body=body)
        self.assertEqual(len(self.native.commits), 1)
        with self.assertRaises(ProviderError) as caught:
            self.request('model', body=body | {'model': 'other'})
        self.assertEqual(caught.exception.code, 'idempotency_conflict')
        self.broker.close()
        self.broker.children.clear()
        self.request('model', body=body)
        self.assertEqual(len(self.native.commits), 1)

    def test_membership_and_profile_authorization_apply_to_listing_and_writing(self):
        result = self.request('models')
        self.assertTrue(result['capabilities']['models'])
        self.assertNotIn('PRIVATE', json.dumps(result))
        self.gateway.viewer = True
        result = self.request('models')
        self.assertFalse(result['capabilities']['models'])
        with self.assertRaises(ProviderError) as caught:
            self.request('model', body={'model': 'after', 'revision': 'a' * 64, 'idempotency_key': str(uuid4())})
        self.assertEqual(caught.exception.status, 403)
        self.gateway.viewer = False
        self.allowed.remove('ana')
        with self.assertRaises(ProviderError) as caught:
            self.request('models')
        self.assertEqual(caught.exception.status, 404)
        self.assertEqual(self.native.commits, [])

    def test_homonymous_profiles_in_two_organizations_and_revocation_before_save(self):
        homes = [self.root / name for name in ('one', 'two')]
        targets = [(ORG_A, AGENT_A, USER_A, 'token-a'), (ORG_B, AGENT_B, USER_B, 'token-b')]
        bindings = []
        for home, (org, agent, _, _) in zip(homes, targets):
            for profile in ('ana', 'bia'):
                (home / 'profiles' / profile).mkdir(parents=True)
            bindings.append(dict(organization_id=org, agent_id=agent, hermes_home=str(home), allow_provider_changes=True, provider_subscription_only=False))
        broker = OfficeProviderBroker(bindings, self.audit, lambda *args: self.allowed, native=self.native, gateway=self.gateway)
        self.addCleanup(broker.close)
        body = dict(model='after', revision='a' * 64, idempotency_key=str(uuid4()))
        broker.request('model', *targets[0], profile_id='ana', body=body)
        original = self.native.set_model

        def revoke(*args, **kwargs):
            self.gateway.viewer = True
            return original(*args, **kwargs)

        with patch.object(self.native, 'set_model', revoke), self.assertRaises(ProviderError) as caught:
            broker.request('model', *targets[1], profile_id='ana', body=body | dict(idempotency_key=str(uuid4())))
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(self.native.commits, [str(homes[0] / 'profiles' / 'ana')])
        for target in targets:
            for pid in self.allowed:
                result = broker.request('snapshot', *target, profile_id=pid)
                self.assertEqual((result['organization_id'], result['agent_id'], result['profile_id']), (*target[:2], pid))
                expected = 'after' if target == targets[0] and pid == 'ana' else 'before'
                self.assertEqual(result['connection']['model'], expected)

    def test_revoked_profile_before_native_commit_cannot_change_model(self):
        original = self.native.set_model

        def revoke(binding, model, activation_lock, **kwargs):
            self.allowed.remove('ana')
            return original(binding, model, activation_lock, **kwargs)

        self.native.set_model = revoke
        with self.assertRaises(ProviderError) as caught:
            self.request('model', body={'model': 'after', 'revision': 'a' * 64, 'idempotency_key': str(uuid4())})
        self.assertEqual(caught.exception.status, 404)
        self.assertEqual(self.native.commits, [])


class ConversationModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.native = office_fixture.FakeNative()
        self.config = {'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                    'profiles': ['default', 'ana', 'bia']}]}
        self.office = OfficeActions(self.config, self.path, self.native)

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    def request(self, operation, **kwargs):
        return self.office.request(operation, ORG_A, AGENT_A, actor_id=USER_A, **kwargs)

    def create(self, model='choice', profile='ana'):
        body = {'kind': 'chat', 'profile_ids': [profile], 'message': 'Test', 'model': model,
                'idempotency_key': str(uuid4())}
        return body, self.request('office_create', body=body,
                                 model_context={'model': model, 'provider': 'openai'})

    def complete(self):
        self.office.tick()
        self.native.complete()
        self.office.tick()

    def detail(self, cid):
        return self.request('office_get', conversation_id=cid)['conversations'][0]

    def rotated_turn(self, target='child'):
        cid = self.create()[1]['conversation_id']
        self.complete()  # Legacy admission and GET without session echo.
        self.request('office_message', conversation_id=cid,
                     body={'message': 'again', 'idempotency_key': str(uuid4())})
        self.office.tick()
        run = list(self.native.runs.values())[-1]
        root = self.native.calls[-1][4]['session_id']
        run.update(status='completed', session_id=target or root, output='after',
                   runtime={'provider': 'openai', 'model': 'actual'})
        return cid, root, run

    def lineage(self, parents):
        def session(profile, sid):
            self.assertEqual(profile, 'ana')
            return {'object': 'hermes.session', 'session': {'id': sid, 'parent_session_id': parents.get(sid),
                    'end_reason': 'compression' if sid in parents.values() else None}}
        self.native.session = Mock(side_effect=session)

    def test_same_session_control(self):
        cid, _, _ = self.rotated_turn(None)
        self.office.tick()
        self.assertEqual(self.detail(cid)['messages'][-1]['text'], 'after')

    def test_rotation_atomic_restart_and_next_turn(self):
        cid, root, run = self.rotated_turn()
        self.lineage({'child': 'middle', 'middle': root})
        with patch.object(self.office.chat_work, 'finish', side_effect=RuntimeError('restart')):
            with self.assertRaises(RuntimeError):
                self.office.tick()
        self.assertFalse(self.office.db.execute('SELECT * FROM office_session_lineage').fetchall())
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, self.native)
        for _ in range(3):
            self.office.tick()
        detail = self.detail(cid)
        self.assertEqual(detail['status'], 'completed')
        self.assertEqual([m['text'] for m in detail['messages']].count('after'), 1)
        self.assertEqual(detail['messages'][-1]['model_evidence'],
                         {'selected': {'provider': 'openai', 'model': 'choice'}, 'effective': run['runtime']})
        self.assertEqual(len([c for c in self.native.calls if c[1] == 'POST']), 2)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_session_lineage').fetchone()[0], 2)
        self.request('office_message', conversation_id=cid,
                     body={'message': 'next', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.assertEqual(self.native.calls[-1][4]['session_id'], 'child')
        next_run = list(self.native.runs.values())[-1]
        next_run.update(session_id='new-tip', status='completed', output='last')
        self.lineage({'new-tip': 'child'})
        self.office.tick()
        self.assertEqual(self.detail(cid)['messages'][-1]['text'], 'last')
        self.assertEqual(self.office.db.execute('SELECT native_session FROM office_session_heads').fetchone()[0], 'new-tip')

    def test_unproven_rotation_recheck_only_get(self):
        cid, root, run = self.rotated_turn()
        self.lineage({})
        for _ in range(3):
            self.office.tick()
        detail = self.detail(cid)
        self.assertEqual(detail['status'], 'failed')
        self.assertEqual(detail['runs'][0]['error_code'], 'native_session_unverified')
        self.assertNotIn('after', json.dumps(detail))
        self.assertNotIn('actual', json.dumps(detail))
        self.lineage({'child': root})
        rid = detail['runs'][0]['id']
        with self.assertRaises(BrokerError):
            self.office.request('office_recheck', ORG_A, AGENT_A, actor_id=USER_B, run_id=rid, body={})
        self.native.calls.clear()
        for _ in range(2):
            self.request('office_recheck', run_id=rid, body={})
            self.office.tick()
        self.assertEqual([c[:3] for c in self.native.calls], [('ana', 'GET', run['run_id'])])
        self.assertEqual([m['text'] for m in self.detail(cid)['messages']].count('after'), 1)

    def test_rotation_approval_cancel_and_late_output(self):
        cid, root, run = self.rotated_turn()
        self.lineage({'child': root})
        run.update(status='waiting_for_approval', execution_generation=9,
                   approval={'request_id': 'wait', 'description': 'Confirmar'})
        self.office.tick()
        current = self.detail(cid)['runs'][0]
        self.assertEqual(current['approval']['request_id'], 'wait')
        self.request('office_approval', run_id=current['id'], body={'request_id': 'wait', 'choice': 'once'})
        self.assertEqual(self.native.calls[-1][:4], ('ana', 'POST', run['run_id'], 'approval'))
        self.assertEqual(self.native.calls[-1][4]['execution_generation'], 9)
        self.request('office_stop', run_id=current['id'], body={})
        self.assertEqual(self.native.calls[-1][:4], ('ana', 'POST', run['run_id'], 'stop'))
        self.office.tick()
        run.update(status='completed')
        self.office.tick()
        self.assertEqual(self.detail(cid)['status'], 'cancelled')
        self.assertNotIn('after', json.dumps(self.detail(cid)))

    def test_rotation_negative_metadata_and_limit(self):
        for case in ('sister', 'fork', 'profile', 'id', 'delegate', 'cycle', 'nine', '404', 'invalid'):
            with self.subTest(case=case):
                cid, root, run = self.rotated_turn('x0')
                parents = {'x0': root}
                if case == 'nine':
                    parents = {f'x{i}': f'x{i+1}' for i in range(8)} | {'x8': root}
                if case == 'cycle':
                    parents = {'x0': 'x1', 'x1': 'x0'}
                if case == 'sister':
                    parents = {'x0': 'shared', root: 'shared'}
                if case == 'profile':
                    parents = {'x0': 'x1', 'x1': root}
                if case == 'invalid':
                    run.update(session_id='../default')
                self.lineage(parents)
                lookup = self.native.session.side_effect

                def metadata(profile, sid):
                    if case == '404':
                        raise BrokerError('native_office_rejected', 404)
                    result = lookup(profile, sid)
                    session = result['session']
                    session['_lineage_root_id'] = 'shared'
                    if case == 'profile' and sid == 'x1':
                        session['profile_id'] = 'bia'
                    if case == 'fork' and sid == root:
                        session['end_reason'] = 'branched'
                    if case == 'id':
                        session['id'] = 'wrong'
                    if case == 'delegate':
                        session['is_internal_child'] = True
                    return result

                self.native.session.side_effect = metadata
                self.office.tick()
                detail = self.detail(cid)
                self.assertEqual(detail['runs'][0]['error_code'], 'native_session_unverified')
                self.assertEqual(detail['status'], 'failed')
                self.assertNotIn('after', json.dumps(detail))
                self.assertLessEqual(self.native.session.call_count, 8)
                if case == 'invalid':
                    self.native.session.assert_not_called()
                self.assertFalse(self.office.db.execute('SELECT * FROM office_session_heads').fetchall())

    def test_rotation_network_budget_survives_restart_and_recovers(self):
        cid, root, _ = self.rotated_turn()
        self.native.session.side_effect = TimeoutError()
        self.office.tick()
        self.assertEqual(self.detail(cid)['runs'][0]['error_code'], 'native_office_unavailable')
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, self.native)
        self.office.tick()
        self.assertEqual(self.detail(cid)['status'], 'queued')
        self.office.tick()
        self.assertEqual(self.detail(cid)['status'], 'failed')
        self.assertEqual(self.native.session.call_count, 3)
        self.request('office_recheck', run_id=self.detail(cid)['runs'][0]['id'], body={})
        self.office.tick()
        self.lineage({'child': root})
        self.office.tick()
        self.assertEqual(self.detail(cid)['status'], 'completed')

    def test_rotation_deadline_and_run_disappearing_after_rotation(self):
        cid, root, run = self.rotated_turn()
        self.native.session.side_effect = TimeoutError()
        self.office.tick()
        self.office.db.execute('UPDATE office_session_checks SET deadline=1')
        self.office.tick()
        failed = self.detail(cid)['runs'][0]
        self.assertEqual(failed['error_code'], 'native_session_unverified')
        self.request('office_recheck', run_id=failed['id'], body={})
        self.lineage({'child': root})
        run.update(status='running')
        self.office.tick()
        self.assertEqual(self.detail(cid)['status'], 'running')
        with patch.object(self.native, 'request', side_effect=BrokerError('native_run_unknown')):
            self.office.tick()
        self.assertEqual(self.detail(cid)['status'], 'failed')
        self.assertNotIn('after', json.dumps(self.detail(cid)))

    def test_rotation_foreign_actor_and_reused_native_run(self):
        body = dict(kind='chat', profile_ids=['ana'], message='Private', idempotency_key=str(uuid4()))
        other = self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_B, body=body)['conversation_id']
        self.complete()
        foreign = self.native.calls[0][4]['session_id']
        cid, root, _ = self.rotated_turn(foreign)
        self.lineage({foreign: root})
        self.office.tick()
        self.native.session.assert_not_called()
        self.assertEqual(self.detail(cid)['status'], 'failed')
        self.assertNotIn('after', json.dumps(self.detail(cid)))
        self.office.request('office_message', ORG_A, AGENT_A, actor_id=USER_B, conversation_id=other,
                            body={'message': 'Next', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.assertEqual(self.native.calls[-1][4]['session_id'], foreign)
        self.complete()
        new = self.create()[1]['conversation_id']
        with patch.object(self.native, 'request', return_value={'run_id': next(iter(self.native.runs)), 'status': 'completed'}):
            self.office.tick()
        self.assertEqual(self.detail(new)['status'], 'failed')
        self.assertFalse(self.detail(new)['runs'][0]['can_recheck'])

    def test_rotation_old_echo_and_cached_chain_do_not_rewind(self):
        cid, root, _ = self.rotated_turn('s8')
        self.lineage({f's{i}': f's{i-1}' for i in range(2, 9)} | {'s1': root})
        self.office.tick()
        self.assertEqual(self.detail(cid)['status'], 'completed')
        old = self.office.db.execute('SELECT * FROM office_runs ORDER BY created LIMIT 1').fetchone()
        self.native.session.reset_mock()
        latest = self.office._latest_runs(cid)[0]
        self.assertEqual(self.office._session_chain(old, {'run_id': old['native_run'], 'session_id': root}), [])
        chain = self.office._session_chain(latest, {'run_id': latest['native_run'], 'session_id': 's8'})
        self.assertEqual(len(chain), 8)
        self.office._commit_chain(latest, chain, latest['created'])
        self.native.session.assert_not_called()
        self.assertEqual(self.office.db.execute('SELECT native_session FROM office_session_heads').fetchone()[0], 's8')

    def test_effective_model_replay_restart_and_later_selection(self):
        body, result = self.create()
        cid = result['conversation_id']
        selected = {'provider': 'openai', 'model': 'choice'}
        fallback = {'provider': 'openrouter', 'model': 'vendor/other:free'}
        request = self.native.request

        def replay(*args, **kwargs):
            answer = request(*args, **kwargs)
            if kwargs.get('key'):
                self.native.complete('Primeira')
                self.native.runs[answer['run_id']].update(runtime=fallback | {'key': 'private-marker'},
                                                         model='choice', requested_runtime=selected)
                answer.update(status='completed', runtime=selected)
            return answer

        with patch.object(self.native, 'request', side_effect=replay):
            self.office.tick()
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, self.native)
        second = {'provider': 'openai', 'model': 'next'}
        self.request('office_message', conversation_id=cid, model_context=second,
                     body={'message': 'Nova', 'model': 'next', 'idempotency_key': str(uuid4())})
        self.office.tick()
        list(self.native.runs.values())[-1].update(runtime=second)
        self.native.complete('Segunda')
        self.office.tick()
        self.request('office_create', body=body, model_context=selected)
        detail = self.detail(cid)
        self.assertEqual(detail['model_override'], 'next')
        self.assertEqual(len(self.native.runs), 2)
        self.assertNotIn('private-marker', json.dumps(detail))
        self.assertNotIn('private-marker', ''.join(self.office.db.iterdump()))
        self.assertEqual([m['model_evidence'] for m in detail['messages'] if m['role'] == 'assistant'],
                         [{'selected': selected, 'effective': fallback}, {'selected': second, 'effective': second}])
        with self.assertRaises(BrokerError):
            self.office.request('office_get', ORG_A, AGENT_A, actor_id=USER_B, conversation_id=cid)

    def test_filtered_selection_keeps_effective_model(self):
        _, result = self.create(model='sample@v1')
        effective = {'provider': 'openai', 'model': 'other'}
        self.office.tick()
        next(iter(self.native.runs.values())).update(runtime=effective)
        self.native.complete()
        self.office.tick()
        reply = self.detail(result['conversation_id'])['messages'][-1]
        saved = self.office.db.execute('SELECT model FROM office_run_models WHERE run=?',
                                       (reply['run_id'],)).fetchone()
        self.assertEqual(saved['model'], 'sample@v1')
        self.assertEqual(reply['model_evidence'], {'selected': None, 'effective': effective})
        self.assertNotIn('sample@v1', json.dumps(reply))

    def test_no_inference_from_requested_top_level_or_invalid_runtime(self):
        selected = {'provider': 'openai', 'model': 'choice'}
        for runtime in (None, [], {'model': 'choice'}, selected | {'provider': 'private-marker'},
                        selected | {'model': 'https://private-marker'}, selected | {'model': 'sk-private-marker'},
                        selected | {'model': 'private-marker@example.test'}, selected | {'model': ['private-marker']}):
            with self.subTest(runtime=runtime):
                _, result = self.create()
                self.office.tick()
                run = list(self.native.runs.values())[-1]
                run.update(model='choice', requested_runtime=selected, runtime=runtime)
                self.native.complete()
                self.office.tick()
                messages = self.detail(result['conversation_id'])['messages']
                self.assertNotIn('model_evidence', messages[0])
                self.assertEqual(messages[-1]['model_evidence'], {'selected': selected, 'effective': None})
                self.assertNotIn('private-marker', ''.join(self.office.db.iterdump()))

    def test_default_without_override_and_wrong_native_identity(self):
        cid = self.request('office_create', body={'kind': 'chat', 'profile_ids': ['ana'], 'message': 'Teste',
                                                'idempotency_key': str(uuid4())})['conversation_id']
        self.office.tick()
        run = next(iter(self.native.runs.values()))
        pair = {'provider': 'openai-codex', 'model': 'test-1'}
        run.update(status='completed', output='Outra resposta', runtime=pair)
        run.pop('profile')  # Hermes can scope the GET solely by its profile route.
        self.office.tick()
        self.assertEqual(self.detail(cid)['messages'][-1]['model_evidence'], {'selected': None, 'effective': pair})
        self.office.db.execute("UPDATE office_messages SET profile='bia' WHERE role='assistant'")
        self.assertNotIn('model_evidence', self.detail(cid)['messages'][-1])

    def test_wrong_native_identity_is_terminal(self):
        for conflict in ({'run_id': 'run_' + uuid4().hex}, {'run_id': None}, {'session_id': 'other'},
                         {'profile': 'bia'}, {'profile_id': 'default'}):
            with self.subTest(conflict=conflict):
                cid, _, run = self.rotated_turn(None)
                run.update(conflict)
                self.office.tick()
                self.assertEqual(self.detail(cid)['status'], 'failed')
                self.assertNotIn('after', json.dumps(self.detail(cid)))

    def test_default_scope_restart_cancellation_and_override_precedence(self):
        pair = dict(provider='openai', model='saved')
        scope = dict(organization_id=ORG_A, agent_id=AGENT_A, actor_id=USER_A, profile_id='ana')

        def start(change, **options):
            body = dict(kind='chat', profile_ids=['ana'], message='Teste', idempotency_key=str(uuid4()), **options)
            return self.request('office_create', body=body, default_context=scope | pair | change,
                                model_context=dict(provider='openai', model=body['model']) if options else None)['conversation_id']

        for conflict in (dict(organization_id=ORG_B), dict(agent_id=AGENT_B), dict(actor_id=USER_B),
                         dict(profile_id='default'), dict(profile_id='bia'), dict(model='sk-PRIVATE'),
                         dict(provider=None), dict(model=None)):
            cid = start(conflict)
            self.complete()
            self.assertNotIn('profile_default', self.detail(cid)['messages'][-1]['model_evidence'])
        self.assertNotIn('PRIVATE', ''.join(self.office.db.iterdump()))
        cid = start({}, model='sample@v1')
        self.complete()
        self.assertNotIn('profile_default', self.detail(cid)['messages'][-1]['model_evidence'])
        cid = start({})
        self.request('office_stop', run_id=self.detail(cid)['runs'][0]['id'], body={})
        self.assertNotIn('model_evidence', json.dumps(self.detail(cid)))
        cid = start({})
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, self.native)
        self.complete()
        self.assertEqual(self.detail(cid)['messages'][-1]['model_evidence']['profile_default'], pair)

    def test_failed_and_partial_runs_do_not_attest_models(self):
        _, result = self.create()
        self.office.tick()
        run = next(iter(self.native.runs.values()))
        run.update(runtime={'provider': 'openai', 'model': 'partial-only'})
        self.office.tick()
        run.update(status='failed', output='Falha')
        self.office.tick()
        message = self.detail(result['conversation_id'])['messages'][-1]
        self.assertEqual(message['text'], 'Falha')
        self.assertNotIn('model_evidence', message)
        self.assertNotIn('partial-only', ''.join(self.office.db.iterdump()))

    def test_separate_profiles_same_output_and_revoked_binding(self):
        ids = {profile: self.create(profile=profile)[1]['conversation_id'] for profile in ('ana', 'bia')}
        self.office.tick()
        for run in self.native.runs.values():
            run.update(runtime={'provider': 'openai', 'model': 'served-' + run['profile']})
        self.native.complete('Mesmo texto')
        self.office.tick()
        for profile, cid in ids.items():
            evidence = self.detail(cid)['messages'][-1]['model_evidence']
            self.assertEqual(evidence['effective']['model'], 'served-' + profile)
            with self.assertRaises(BrokerError):
                self.office.request('office_get', platform_fixture.ORG_B, platform_fixture.AGENT_B,
                                    actor_id=USER_A, conversation_id=cid)
        self.office.bindings[(ORG_A, AGENT_A)] = frozenset(('default', 'bia'))
        self.assertNotIn('model_evidence', self.detail(ids['ana'])['messages'][-1])

    def test_override_survives_restart_resumed_session_and_null_reset(self):
        body, result = self.create()
        cid = result['conversation_id']
        self.assertEqual(self.detail(cid)['model_override'], 'choice')
        self.complete()
        admission = next(call for call in self.native.calls if call[1] == 'POST')
        self.assertEqual((admission[4]['model'], admission[4]['provider']), ('choice', 'openai'))
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, self.native)
        self.assertEqual(self.detail(cid)['model_override'], 'choice')
        self.request('office_message', conversation_id=cid, body={'message': 'Next', 'idempotency_key': str(uuid4())})
        self.complete()
        second = [call for call in self.native.calls if call[1] == 'POST'][-1]
        self.assertEqual(second[4]['model'], 'choice')
        self.assertEqual(second[4]['session_id'], admission[4]['session_id'])
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Default', 'model': None, 'idempotency_key': str(uuid4())}, model_context=None)
        self.complete()
        self.assertIsNone(self.detail(cid)['model_override'])
        last = [call for call in self.native.calls if call[1] == 'POST'][-1][4]
        self.assertNotIn('model', last)
        self.assertEqual(last['session_id'], admission[4]['session_id'])
        # A replay returns the conversation, never restores the older override.
        self.request('office_create', body=body, model_context={'model': 'choice', 'provider': 'openai'})
        self.assertIsNone(self.detail(cid)['model_override'])

    def test_selection_scoped_to_conversation_actor_and_immutable_run(self):
        _, result = self.create()
        cid = result['conversation_id']
        _, sibling = self.create(model='sibling')
        self.assertEqual(self.detail(sibling['conversation_id'])['model_override'], 'sibling')
        self.assertEqual(self.detail(cid)['model_override'], 'choice')
        with self.assertRaises(BrokerError):
            self.office.request('office_get', ORG_A, AGENT_A, actor_id=USER_B, conversation_id=cid)
        self.native.lose_acceptance = True
        self.office.tick()
        self.office.tick()
        admissions = [call for call in self.native.calls if call[1] == 'POST' and call[4]['model'] == 'choice']
        self.assertGreaterEqual(len(admissions), 2)
        self.assertEqual(admissions[0][4], admissions[1][4])
        self.assertEqual(admissions[0][5], admissions[1][5])

    def test_unvalidated_context_and_meeting_override_rejected(self):
        body = {'kind': 'chat', 'profile_ids': ['ana'], 'message': 'Test', 'model': 'choice',
                'idempotency_key': str(uuid4())}
        for kwargs in ({}, {'model_context': {'model': 'other', 'provider': 'openai'}},
                       {'model_context': {'model': 'choice', 'provider': 'unknown'}}):
            with self.assertRaises(BrokerError):
                self.request('office_create', body=body, **kwargs)
        with self.assertRaises(BrokerError):
            self.request('office_create', body=body | {'kind': 'meeting', 'profile_ids': ['ana', 'bia']},
                         model_context={'model': 'choice', 'provider': 'openai'})


class ModelApiTests(unittest.TestCase):
    bindings: platform_fixture.HermesBindings
    gateway: platform_fixture.SupabaseGateway
    upstream = platform_fixture.PlatformTests.upstream
    headers = platform_fixture.PlatformTests.headers
    tearDown = platform_fixture.PlatformTests.tearDown

    def setUp(self):
        platform_fixture.PlatformTests.setUp(self)
        self.provider_calls, self.office_calls = [], []
        self.cid = str(uuid4())

        def provider_request(operation, org, agent, **kwargs):
            self.provider_calls.append((operation, org, agent, kwargs))
            if operation == 'model':
                return dict(profile_id=kwargs['profile_id'], status='saved', provider='openai', model='choice',
                            idempotency_key=kwargs['body']['idempotency_key'], previous_revision='a' * 64, revision='b' * 64)
            return {'enabled': True, 'profile_id': kwargs['profile_id'], 'capabilities': {'models': True},
                    'connection': {'provider': 'openai', 'model': kwargs.get('body', {}).get('model', 'before')},
                    'models': [{'id': 'choice', 'name': 'choice'}]}

        def office_request(operation, org, agent, **kwargs):
            self.office_calls.append((operation, org, agent, kwargs))
            return {'enabled': True, 'capabilities': {'chat': True},
                    'conversations': [{'id': self.cid, 'kind': 'chat', 'profile_ids': ['ana']}]}

        self.bindings.provider_client = lambda organization_id, agent_id: types.SimpleNamespace(supports_profiles=True, request=provider_request)
        self.bindings.provider_subscription_only = lambda organization_id, agent_id: False
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
            office_operations=types.SimpleNamespace(request=office_request)), base_url='http://127.0.0.1:4187')
        self.query = {'organization_id': ORG_A, 'profile_id': 'ana'}
        self.origin_headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}

    def test_admission_default_from_native_profile_not_client_or_later_settings(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.gateway, 'require_operator'):
            root = Path(temp).resolve()
            (root / 'profiles' / 'ana').mkdir(parents=True)
            (root / 'audit').mkdir()
            cfg = {'model': {'default': 'before', 'provider': 'openai', 'extra': 'PRIVATE'}}
            config = Mock()
            config.read_raw_config_readonly.return_value = cfg
            config.load_env.return_value = {'OPENAI_API_KEY': 'PRIVATE'}
            native = Mock()

            def status(binding):
                self.assertEqual(Path(binding['hermes_home']), root / 'profiles' / 'ana')
                event = worker.status(root / 'profiles' / 'ana', Mock(), config, binding['profile_id'])
                return NativeProviderAdapter._result(event)

            native.status.side_effect = status
            broker = OfficeProviderBroker([dict(organization_id=ORG_A, agent_id=AGENT_A,
                hermes_home=str(root), allow_provider_changes=True, provider_subscription_only=False)],
                root / 'audit', lambda organization_id, agent_id: {'ana'}, native=native, gateway=provider_fixture.MemoryGateway())
            self.addCleanup(broker.close)
            self.bindings.provider_client = lambda organization_id, agent_id: types.SimpleNamespace(supports_profiles=True, request=broker.request)
            runs = office_fixture.FakeNative()
            office = OfficeActions({'bindings': [dict(organization_id=ORG_A, agent_id=AGENT_A, profiles=['ana'])]},
                                   str(root / 'office.sqlite'), runs)
            self.addCleanup(office.db.close)
            self.bindings.office_client = lambda organization_id, agent_id: office
            base = f'/api/agents/{AGENT_A}/office/conversations'

            def post(path, body):
                return self.client.post(path, params={'organization_id': ORG_A}, headers=self.origin_headers, json=body)

            body = dict(kind='chat', profile_ids=['ana'], message='Teste', idempotency_key=str(uuid4()))
            saved = dict(provider='openai', model='before')
            self.assertEqual(post(base, body | {'default_context': saved}).status_code, 400)
            result = post(base, body)
            self.assertEqual(result.status_code, 200, result.text)
            cid = result.json()['conversation_id']
            cfg['model']['default'] = 'later'
            self.assertEqual(post(base, body).json()['conversation_id'], cid)
            path = base + '/' + cid + '/messages'
            for model in ('later', 'later', None):
                office.tick()
                run = list(runs.runs.values())[-1]
                run.update(runtime={'provider': 'openai', 'model': model})
                runs.complete()
                if len(runs.runs) == 2:
                    run.update(session_id='compressed')
                    parent = runs.calls[-1][4]['session_id']
                    office.tick()
                    failed = office.request('office_get', ORG_A, AGENT_A, actor_id=USER_A, conversation_id=cid)['conversations'][0]['runs'][0]
                    self.assertTrue(failed['can_recheck'])
                    runs.session = Mock(side_effect=lambda profile, sid: {'object': 'hermes.session',
                        'session': {'id': sid, 'parent_session_id': parent if sid == 'compressed' else None,
                                    'end_reason': 'compression' if sid == parent else None}})
                    retry = f"/api/agents/{AGENT_A}/office/runs/{failed['id']}/recheck"
                    self.assertEqual(post(retry, {'session_id': 'compressed'}).status_code, 400)
                    self.assertEqual(post(retry, {}).status_code, 200)
                office.tick()
                if len(runs.runs) < 3:
                    turn: dict = dict(message='Teste', idempotency_key=str(uuid4()))
                    if len(runs.runs) == 2:
                        turn['model'] = None
                    self.assertEqual(post(path, turn).status_code, 200)
            detail = office.request('office_get', ORG_A, AGENT_A, actor_id=USER_A, conversation_id=cid)['conversations'][0]
            later = dict(provider='openai', model='later')
            self.assertEqual([m['model_evidence'] for m in detail['messages'] if m['role'] == 'assistant'], [
                dict(selected=None, profile_default=saved, effective=later),
                dict(selected=None, profile_default=later, effective=later),
                dict(selected=None, profile_default=later, effective=None)])
            self.assertIsNone(detail['model_override'])
            for *_, payload, key in runs.calls:
                if key:
                    self.assertFalse({'model', 'provider', 'profile_default'} & payload.keys())
            self.assertNotIn('PRIVATE', ''.join(office.db.iterdump()))
            native.models.assert_not_called()
            native.set_model.assert_not_called()

    def test_unavailable_receipt_keeps_the_reply_unconfirmed(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        native = office_fixture.FakeNative()
        office = OfficeActions({'bindings': [dict(organization_id=ORG_A, agent_id=AGENT_A, profiles=['default'])]},
                               str(Path(temp) / 'office.sqlite'), native)
        self.addCleanup(office.db.close)
        office.profile_controls = Mock()
        office.profile_controls.request.side_effect = BrokerError('broker_unavailable')
        chat = office.request('office_create', ORG_A, AGENT_A, USER_A, body=dict(
            kind='chat', profile_ids=['default'], message='Teste', idempotency_key=str(uuid4())))['conversation_id']
        office.tick()
        native.complete()
        office.tick()
        detail = office.request('office_get', ORG_A, AGENT_A, USER_A, conversation_id=chat)['conversations'][0]
        reply = detail['messages'][-1]
        self.assertEqual(detail['runs'][0]['status'], 'completed')
        self.assertEqual(reply['role'], 'assistant')
        self.assertIsNone(reply['model_evidence']['effective'])
        self.assertEqual(office.profile_controls.request.call_args.args[0], 'profiles_run_model')

    def test_p0_two_profiles_keep_own_model_from_panel_to_new_conversation(self):
        """PRD 8.1: real HTTP, broker, worker process and config files; synthetic Hermes and catalog."""
        named = 'agent-0123456789abcdef'
        fixture = office_provider_fixture.NativeOfficeProcessTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        (fixture.source / 'hermes_cli' / 'codex_models.py').write_text(
            "def _fetch_models_from_api(access_token, base_url): return ['model-a', 'model-b', 'model-c']\n")
        homes = {'default': fixture.home, named: fixture.home / 'profiles' / named}
        homes[named].mkdir(mode=0o700, parents=True)
        for pid, home in homes.items():
            (home / 'auth.json').write_text(json.dumps({'providers': {'openai-codex': {
                'tokens': {'access_token': 'PRIVATE_' + pid, 'refresh_token': 'PRIVATE_' + pid}}}}))
            (home / 'config.yaml').write_text(json.dumps({'model': {'provider': 'openai-codex', 'default': 'model-a'},
                                                         'keep': pid}))
        credentials = {pid: (home / 'auth.json').read_bytes() for pid, home in homes.items()}

        def upstream(request):
            if request.url.path == '/rest/v1/memberships':
                return httpx.Response(200, json=[{'organization_id': ORG_A, 'role': 'operator'}])
            if request.url.path.startswith('/rest/v1/rpc/'):
                return httpx.Response(200, json=[])
            return self.upstream(request)

        class ConfiguredNative(office_fixture.FakeNative):
            """Like Hermes: resolves the default when the run starts and reports the model only in its receipt."""
            def request(self, profile, method, run_id=None, action=None, body=None, key=None):
                answer = super().request(profile, method, run_id, action, body, key)
                if method == 'POST' and not run_id:
                    saved = json.loads((homes[profile] / 'config.yaml').read_text())['model']
                    self.runs[answer['run_id']]['runtime'] = {'provider': '', 'model': '', 'route_source': 'global'}
                    with closing(sqlite3.connect(homes[profile] / 'state.db')) as db:
                        db.execute('CREATE TABLE session_admissions(admission_id,request_id,principal_id,status,outcome)')
                        db.execute('CREATE TABLE state_meta(key,value)')
                        db.execute("INSERT INTO session_admissions VALUES('one',?,'api','terminal','completed')", (answer['run_id'],))
                        db.execute("INSERT INTO state_meta VALUES('gateway.admission.result.v1.one',?)", (json.dumps(
                            {'result': {'provider': saved['provider'], 'model': saved['default']}}),))
                        db.commit()
                return answer

        gateway = platform_fixture.SupabaseGateway(self.settings, httpx.MockTransport(upstream))
        audit = fixture.root / 'audit'
        audit.mkdir()
        broker = OfficeProviderBroker([dict(organization_id=ORG_A, agent_id=AGENT_A, hermes_home=str(fixture.home),
            allow_provider_changes=True, provider_subscription_only=False)], audit,
            lambda *args: set(homes), native=fixture.adapter, gateway=gateway)
        self.addCleanup(broker.close)
        runs = ConfiguredNative()
        office = OfficeActions({'bindings': [dict(organization_id=ORG_A, agent_id=AGENT_A, profiles=list(homes))]},
                               str(fixture.root / 'office.sqlite'), runs)
        self.addCleanup(office.db.close)

        class Controls:
            def request(self, operation, org, agent, **kwargs):
                if operation != 'profiles_run_model':
                    raise BrokerError('broker_unavailable')
                return executed_model(homes[kwargs['profile_id']], kwargs['native_run'])

        office.profile_controls = Controls()
        self.bindings.provider_client = lambda *args: OfficeProviderClient('/unused')
        self.bindings.office_client = lambda *args: office
        client = TestClient(create_app(settings=self.settings, gateway=gateway, bindings=self.bindings),
                            base_url='http://127.0.0.1:4187')
        self.addCleanup(client.close)
        base = f'/api/agents/{AGENT_A}/'

        def call(method, path, profile=None, **kwargs):
            params = {'organization_id': ORG_A} | ({'profile_id': profile} if profile else {})
            response = client.request(method, base + path, params=params, headers=self.origin_headers, **kwargs)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn('PRIVATE', response.text)
            return response.json()

        def reload():
            result = {}
            for pid in homes:
                for path in ('provider', 'provider/models'):
                    data = call('GET', path, pid)
                    self.assertEqual((data['organization_id'], data['agent_id'], data['profile_id']), (ORG_A, AGENT_A, pid))
                    self.assertEqual(result.setdefault(pid, data['connection']['model']), data['connection']['model'])
            return result

        def save(pid, model):
            data = call('POST', 'provider/model', pid, json=dict(model=model, idempotency_key=str(uuid4())))
            self.assertEqual((data['profile_id'], data['connection']['model']), (pid, model))

        # The Unix peer check is covered elsewhere; keep both ends of the wire protocol and its JSON.
        with patch.object(OperationClient, 'request', lambda _self, operation, org, agent, **kwargs:
                          json.loads(json.dumps(broker.request(operation, org, agent, **kwargs)))):
            self.assertEqual(reload(), {'default': 'model-a', named: 'model-a'})
            save(named, 'model-b')
            self.assertEqual(reload(), {'default': 'model-a', named: 'model-b'})
            save('default', 'model-c')
            expected = {'default': 'model-c', named: 'model-b'}
            self.assertEqual(reload(), expected)
            chats = {pid: call('POST', 'office/conversations', json=dict(kind='chat', profile_ids=[pid],
                     message='Teste', idempotency_key=str(uuid4())))['conversation_id'] for pid in homes}
            office.tick()
            runs.complete()
            office.tick()
            for pid, cid in chats.items():
                conversation = call('GET', 'office/conversations/' + cid)['conversations'][0]
                reply, pair = conversation['messages'][-1], dict(provider='openai-codex', model=expected[pid])
                self.assertIsNone(conversation['model_override'])
                self.assertEqual(conversation['runs'][0]['status'], 'completed')
                self.assertEqual((reply['profile_id'], reply['run_id']), (pid, conversation['runs'][0]['id']))
                self.assertEqual(reply['model_evidence'], dict(selected=None, profile_default=pair, effective=pair))
        for _, method, _, _, payload, key in runs.calls:
            if method == 'POST' and key:
                self.assertFalse({'model', 'provider'} & payload.keys())
        for pid, home in homes.items():
            self.assertEqual((home / 'auth.json').read_bytes(), credentials[pid])
            self.assertEqual(json.loads((home / 'config.yaml').read_text()),
                             {'model': {'provider': 'openai-codex', 'default': expected[pid]}, 'keep': pid})

    def test_unavailable_or_mismatched_snapshot_keeps_chat_without_attestation(self):
        client = types.SimpleNamespace(supports_profiles=True, request=Mock())
        self.bindings.provider_client = lambda organization_id, agent_id: client
        connection = dict(provider='openai', model='before', status='configured', credential_scope='own')
        data = dict(enabled=True, profile_id='ana', connection=connection)
        cases = [ProviderError(), data | {'profile_id': 'default'}, data | {'agent_id': AGENT_B},
                 data | {'organization_id': ORG_B}, data | {'enabled': False},
                 data | {'connection': connection | {'model': 'sk-PRIVATE'}},
                 data | {'connection': connection | {'credential_scope': 'inherited'}},
                 data | {'connection': connection | {'credential_scope': None}}]
        client.request.side_effect = cases
        with patch.object(self.gateway, 'require_operator'):
            for _ in cases:
                result = self.client.post(f'/api/agents/{AGENT_A}/office/conversations',
                    params={'organization_id': ORG_A}, headers=self.origin_headers,
                    json=dict(kind='chat', profile_ids=['ana'], message='Teste', idempotency_key=str(uuid4())))
                self.assertEqual(result.status_code, 200, result.text)
                self.assertNotIn('default_context', self.office_calls[-1][3])
        self.assertEqual(client.request.call_count, len(cases))
        for call in client.request.call_args_list:
            self.assertEqual(call.args, ('snapshot', ORG_A, AGENT_A))
            self.assertEqual(call.kwargs, dict(actor_id=USER_A, requester_token='token-a', profile_id='ana'))

    def test_optional_default_does_not_overflow_office_socket_or_assume_legacy_root(self):
        data = dict(enabled=True, profile_id='default', connection=dict(provider='openai', model='before',
                    status='configured', credential_scope='own'))
        client = types.SimpleNamespace(supports_profiles=True, request=Mock(return_value=data))
        self.bindings.provider_client = lambda organization_id, agent_id: client
        with patch.object(self.gateway, 'require_operator'):
            for message, expected in [('ok', True), ('á' * 2640, False), ('legacy', False)]:
                if message == 'legacy':
                    client.supports_profiles = False
                    data.pop('profile_id')
                result = self.client.post(f'/api/agents/{AGENT_A}/office/conversations',
                    params={'organization_id': ORG_A}, headers=self.origin_headers,
                    json=dict(kind='chat', profile_ids=['default'], message=message, idempotency_key=str(uuid4())))
                self.assertEqual(result.status_code, 200, result.text)
                operation, org, agent, kwargs = self.office_calls[-1]
                wire = dict(operation=operation, organization_id=org, agent_id=agent, **kwargs)
                self.assertLess(len(json.dumps(wire, separators=(',', ':'))), 16384)
                self.assertEqual('default_context' in kwargs, expected)

    def test_provider_routes_preserve_parent_profile_auth_and_write_permissions(self):
        base = f'/api/agents/{AGENT_A}/provider'
        response = self.client.get(base + '/models', params=self.query, headers=self.headers())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['profile_id'], 'ana')
        self.assertEqual(response.json()['organization_id'], ORG_A)
        self.assertEqual(response.json()['agent_id'], AGENT_A)
        body = {'model': 'choice', 'revision': 'a' * 64, 'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.post(base + '/model', params=self.query, headers=self.headers(), json=body).status_code, 400)
        self.assertEqual(self.client.post(base + '/model', params=self.query, headers=self.origin_headers, json=body).status_code, 403)
        self.assertEqual(len(self.provider_calls), 1)
        with patch.object(self.gateway, 'require_operator'):
            response = self.client.post(base + '/model', params=self.query, headers=self.origin_headers, json=body)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['model'], 'choice')
            self.assertEqual(self.client.post(base + '/model', params=self.query, headers=self.origin_headers,
                             json=body | {'provider': 'other'}).status_code, 400)
        self.assertEqual(self.provider_calls[-1], ('model', ORG_A, AGENT_A,
            {'actor_id': USER_A, 'requester_token': 'token-a', 'profile_id': 'ana', 'body': body}))
        self.assertEqual(self.client.get(base + '/models', params=self.query, headers=self.headers('token-b')).status_code, 404)

    def test_chat_validates_catalog_for_actual_conversation_profile_without_changing_default(self):
        base = f'/api/agents/{AGENT_A}/office/conversations'
        query = {'organization_id': ORG_A}
        body = {'kind': 'chat', 'profile_ids': ['ana'], 'model': 'choice', 'message': 'Test',
                'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'require_operator'):
            response = self.client.post(base, params=query, headers=self.origin_headers, json=body)
            self.assertEqual(response.status_code, 200, response.text)
            path = base + '/' + self.cid + '/messages'
            response = self.client.post(path, params=query, headers=self.origin_headers,
                json={'message': 'Resume', 'model': 'choice', 'idempotency_key': str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            calls_before = len(self.office_calls)
            response = self.client.post(base, params=query, headers=self.origin_headers, json=body | {'model': 'missing'})
            self.assertEqual(response.status_code, 400, response.text)
            self.assertEqual(len(self.office_calls), calls_before)
        self.assertTrue(all(call[0] == 'models' for call in self.provider_calls))
        self.assertTrue(all(call[3]['profile_id'] == 'ana' for call in self.provider_calls))
        writes = [call for call in self.office_calls if call[0] in ('office_create', 'office_message')]
        self.assertEqual(len(writes), 2)
        for call in writes:
            self.assertEqual(call[3]['model_context'], {'model': 'choice', 'provider': 'openai'})
            self.assertEqual(call[3]['actor_id'], USER_A)
