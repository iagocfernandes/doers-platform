"""Slack ingress through real OfficeActions and its native run interface."""
import asyncio
import hashlib
import hmac
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.office_actions import OfficeActions
from backend.operations import BrokerError
from backend.slack_team_channels import HermesSlackTransport, MAX_INPUT_TEXT, MAX_OUTPUT_TEXT
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, AGENT_A, USER_A


TEAM = 'T_DOERS'
CHANNEL = 'C_TEAM'
SLACK_USER = 'U_IAGO'
APP = 'A_DOERS'
SIGNING_SECRET = 'fixture-slack-signing-secret'


class FixtureSlackTransport:
    def __init__(self):
        self.calls = []
        self.lose_acknowledgement = False

    def post_message(self, **request):
        self.calls.append(dict(request))
        if self.lose_acknowledgement:
            self.lose_acknowledgement = False
            raise BrokerError('fixture_lost_acknowledgement')
        return {'ts': f'1800000000.{len(self.calls):06d}'}


class FixtureSlackCapabilities:
    def __init__(self):
        self.allowed, self.calls = True, []

    def authorize_slack_team_channel(self, **context):
        self.calls.append(dict(context))
        return self.allowed


class SlackTeamChannelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.native = FakeNative()
        self.transport = FixtureSlackTransport()
        self.capabilities = FixtureSlackCapabilities()
        self.config = self.configuration()
        self.office = OfficeActions(self.config, self.path, native=self.native,
                                    slack_transport=self.transport,
                                    slack_capabilities=self.capabilities)

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    @staticmethod
    def configuration(participants=None):
        return {
            'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A,
                          'profiles': ['default', 'product-engineer']}],
            'slack_signing_secrets': {TEAM: SIGNING_SECRET},
            'slack_team_channels': [{
                'organization_id': ORG_A, 'agent_id': AGENT_A, 'actor_id': USER_A,
                'profile_id': 'product-engineer', 'app_id': APP,
                'team_id': TEAM, 'channel_id': CHANNEL,
                'participant_user_ids': participants or [SLACK_USER],
                'event_types': ['app_mention'],
            }],
        }

    def event(self, event_id='Ev_1', ts='1795700000.000100', **event_changes):
        event = {'type': 'app_mention', 'channel': CHANNEL, 'user': SLACK_USER,
                 'text': '<@U_STEVE> prepare o resumo', 'ts': ts} | event_changes
        return {'type': 'event_callback', 'api_app_id': APP,
                'event_id': event_id, 'team_id': TEAM, 'event': event}

    def ingest(self, payload):
        raw_body = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        timestamp = str(int(time.time()))
        signature = 'v0=' + hmac.new(
            SIGNING_SECRET.encode(), f'v0:{timestamp}:{raw_body}'.encode(), hashlib.sha256).hexdigest()
        return self.office.request('slack_event_ingest', ORG_A, AGENT_A,
                                   raw_body=raw_body, timestamp=timestamp, signature=signature)

    def status(self, event_id='Ev_1'):
        return self.office.request('slack_event_get', ORG_A, AGENT_A, actor_id=USER_A,
                                   team_id=TEAM, event_id=event_id)['slack_event']

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(BrokerError) as raised:
            function(*args, **kwargs)
        self.assertEqual(raised.exception.code, code)

    def finish(self, output='Resposta confirmada pelo Hermes.'):
        self.office.tick()
        self.native.complete(output)
        self.office.tick()

    def restart(self, config=None):
        self.office.db.close()
        self.office = OfficeActions(config or self.config, self.path, native=self.native,
                                    slack_transport=self.transport,
                                    slack_capabilities=self.capabilities)

    def test_authorized_event_runs_explicit_profile_and_replies_in_root_thread(self):
        accepted = self.ingest(self.event())['slack_event']
        self.assertEqual(accepted['status'], 'accepted')
        self.assertEqual(accepted['identity'], {
            'organization_id': ORG_A, 'agent_id': AGENT_A,
            'actor_id': USER_A, 'profile_id': 'product-engineer'})
        self.assertEqual(self.native.calls, [])
        self.finish()

        admission = next(call for call in self.native.calls if call[1] == 'POST')
        self.assertEqual(admission[0], 'product-engineer')
        self.assertEqual(admission[4]['input'], '<@U_STEVE> prepare o resumo')
        self.assertTrue(admission[4]['session_id'].startswith('office_'))
        self.assertEqual(len(self.transport.calls), 1)
        delivery = self.transport.calls[0]
        self.assertEqual((delivery['team_id'], delivery['channel_id'], delivery['thread_ts']),
                         (TEAM, CHANNEL, '1795700000.000100'))
        self.assertEqual(delivery['text'], 'Resposta confirmada pelo Hermes.')
        self.assertGreaterEqual(len(self.capabilities.calls), 3)
        self.assertTrue(all(call['profile_id'] == 'product-engineer'
                            and call['operation'] == 'receive_and_reply'
                            for call in self.capabilities.calls))
        self.assertEqual(self.status()['status'], 'delivered')
        self.assertIsNotNone(self.status()['outbound_ts'])

    def test_ingress_requires_valid_fresh_slack_signature_and_resolves_actor_from_binding(self):
        payload = self.event()
        raw_body = json.dumps(payload, separators=(',', ':'))
        timestamp = str(int(time.time()))
        signature = 'v0=' + hmac.new(
            SIGNING_SECRET.encode(), f'v0:{timestamp}:{raw_body}'.encode(), hashlib.sha256).hexdigest()

        self.assert_code('invalid_slack_signature', self.office.request,
                         'slack_event_ingest', ORG_A, AGENT_A, actor_id=USER_A,
                         raw_body=raw_body, timestamp=timestamp, signature=signature)
        self.assert_code('invalid_change', self.office.request,
                         'slack_event_ingest', ORG_A, AGENT_A, payload=payload)
        self.assert_code('invalid_slack_signature', self.office.request,
                         'slack_event_ingest', ORG_A, AGENT_A, raw_body=raw_body,
                         timestamp=timestamp, signature='v0=' + '0' * 64)
        stale = str(int(time.time()) - 301)
        stale_signature = 'v0=' + hmac.new(
            SIGNING_SECRET.encode(), f'v0:{stale}:{raw_body}'.encode(), hashlib.sha256).hexdigest()
        self.assert_code('stale_slack_signature', self.office.request,
                         'slack_event_ingest', ORG_A, AGENT_A, raw_body=raw_body,
                         timestamp=stale, signature=stale_signature)
        foreign_app = self.event() | {'api_app_id': 'A_OTHER'}
        foreign_raw = json.dumps(foreign_app, separators=(',', ':'))
        foreign_signature = 'v0=' + hmac.new(
            SIGNING_SECRET.encode(), f'v0:{timestamp}:{foreign_raw}'.encode(), hashlib.sha256).hexdigest()
        self.assert_code('slack_app_forbidden', self.office.request,
                         'slack_event_ingest', ORG_A, AGENT_A, raw_body=foreign_raw,
                         timestamp=timestamp, signature=foreign_signature)
        self.assertEqual(self.office.db.execute(
            'SELECT count(*) FROM office_slack_events').fetchone()[0], 0)

        accepted = self.office.request('slack_event_ingest', ORG_A, AGENT_A,
                                       raw_body=raw_body, timestamp=timestamp,
                                       signature=signature)['slack_event']
        self.assertEqual(accepted['identity']['actor_id'], USER_A)

    def test_hermes_native_transport_uses_workspace_channel_and_root_thread(self):
        class Adapter:
            def __init__(self):
                self.calls = []

            async def send(self, *args, **kwargs):
                self.calls.append((args, kwargs))
                return SimpleNamespace(success=True, message_id='1795700000.999999')

        adapter = Adapter()
        loop = asyncio.new_event_loop()
        worker = threading.Thread(target=loop.run_forever)
        worker.start()
        try:
            result = HermesSlackTransport(adapter, loop).post_message(
                team_id=TEAM, channel_id=CHANNEL, thread_ts='1795700000.000100',
                text='Resposta do Hermes.', idempotency_key='ignored-native-boundary')
            self.assertEqual(result, {'ts': '1795700000.999999'})
            self.assertEqual(adapter.calls, [((CHANNEL, 'Resposta do Hermes.'), {
                'reply_to': '1795700000.000100',
                'metadata': {'team_id': TEAM, 'thread_id': '1795700000.000100'},
            })])
        finally:
            loop.call_soon_threadsafe(loop.stop)
            worker.join()
            loop.close()

    def test_replay_restart_and_followup_keep_one_conversation_and_correct_run(self):
        payload = self.event()
        conversation = self.ingest(payload)['slack_event']['conversation_id']
        self.finish('Primeira resposta.')
        self.restart()
        replay = self.ingest(payload)
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['slack_event']['conversation_id'], conversation)
        before_runs = len(self.native.runs)

        followup = self.event('Ev_2', '1795700000.000200',
                              thread_ts='1795700000.000100', text='Inclua os riscos.')
        self.assertEqual(self.ingest(followup)['slack_event']['conversation_id'], conversation)
        self.office.tick()
        followup_admission = [call for call in self.native.calls if call[1] == 'POST'][-1]
        self.assertEqual(followup_admission[0], 'product-engineer')
        self.assertEqual(followup_admission[4]['input'], 'Inclua os riscos.')
        self.native.complete('Riscos incluídos.')
        self.office.tick()
        self.assertEqual(len(self.native.runs), before_runs + 1)
        self.assertEqual(len(self.transport.calls), 2)
        self.assertEqual(self.transport.calls[-1]['thread_ts'], '1795700000.000100')
        self.assertEqual(self.transport.calls[-1]['text'], 'Riscos incluídos.')

    def test_lost_ack_is_uncertain_and_never_retried_automatically(self):
        self.ingest(self.event())
        self.office.tick()
        self.native.complete('Resposta possivelmente entregue.')
        self.transport.lose_acknowledgement = True
        self.office.tick()
        self.assertEqual(self.status()['status'], 'uncertain')
        self.assertEqual(len(self.transport.calls), 1)
        self.restart()
        self.office.tick()
        self.assertEqual(self.status()['status'], 'uncertain')
        self.assertEqual(len(self.transport.calls), 1)

    def test_revocation_is_rechecked_after_native_completion_before_delivery(self):
        self.ingest(self.event())
        self.office.tick()
        self.native.complete('Não deve sair.')
        self.capabilities.allowed = False
        self.restart()
        self.office.tick()
        self.assertEqual(self.status()['status'], 'revoked')
        self.assertEqual(self.transport.calls, [])

    def test_capability_revoked_before_tick_blocks_native_admission(self):
        self.ingest(self.event())
        self.capabilities.allowed = False
        self.office.tick()
        self.assertEqual(self.status()['status'], 'revoked')
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.transport.calls, [])

    def test_ingress_racing_with_tick_is_revalidated_at_run_admission(self):
        tick_inside, release_tick = threading.Event(), threading.Event()

        def paused_work_admission():
            tick_inside.set()
            release_tick.wait(2)

        errors = []

        def tick():
            try:
                self.office.tick()
            except Exception as error:
                errors.append(error)

        with patch.object(self.office.work_execution, 'admit', side_effect=paused_work_admission):
            worker = threading.Thread(target=tick)
            worker.start()
            self.assertTrue(tick_inside.wait(2))
            self.ingest(self.event())
            self.capabilities.allowed = False
            release_tick.set()
            worker.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.status()['status'], 'revoked')
        self.assertEqual(self.native.calls, [])

    def test_capability_expiring_after_admission_blocks_only_delivery(self):
        self.ingest(self.event())
        self.office.tick()
        self.assertTrue(any(call[1] == 'POST' for call in self.native.calls))
        self.capabilities.allowed = False
        self.native.complete('Resultado concluído, mas entrega revogada.')
        self.office.tick()
        self.assertEqual(self.status()['status'], 'revoked')
        self.assertEqual(self.transport.calls, [])

    def test_destination_participant_conflict_and_limits_are_fail_closed(self):
        self.assert_code('slack_destination_forbidden', self.ingest,
                         self.event(channel='C_OTHER'))
        self.assert_code('slack_participant_forbidden', self.ingest,
                         self.event(user='U_OTHER'))
        self.assert_code('unsupported_slack_event', self.ingest,
                         self.event(bot_id='B_BOT'))
        self.assert_code('invalid_slack_event', self.ingest,
                         self.event(text='x' * (MAX_INPUT_TEXT + 1)))
        self.ingest(self.event())
        self.assert_code('slack_event_conflict', self.ingest,
                         self.event(text='mesmo ID, outro conteúdo'))
        with patch('backend.slack_team_channels.MAX_EVENTS_PER_TARGET', 1):
            self.assert_code('slack_event_limit', self.ingest,
                             self.event('Ev_2', '1795700001.000100'))
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.transport.calls, [])

    def test_crash_rolls_back_run_and_restart_without_replay_cannot_admit_it(self):
        original = self.office._enqueue

        def crash_after_enqueue(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError('simulated process loss')

        with patch.object(self.office, '_enqueue', side_effect=crash_after_enqueue):
            self.assertRaises(RuntimeError, self.ingest, self.event())
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 0)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0], 0)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_slack_events').fetchone()[0], 0)
        self.restart()
        self.office.tick()
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.transport.calls, [])

    def test_concurrent_replay_creates_one_run_and_one_delivery(self):
        start = threading.Barrier(3)
        results, errors = [], []

        def admit():
            try:
                start.wait()
                results.append(self.ingest(self.event()))
            except Exception as error:
                errors.append(error)

        workers = [threading.Thread(target=admit) for _ in range(2)]
        for worker in workers:
            worker.start()
        start.wait()
        for worker in workers:
            worker.join()
        self.assertEqual(errors, [])
        self.assertEqual(sorted(result['replayed'] for result in results), [False, True])
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 1)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0], 1)
        self.finish('Uma resposta.')
        self.assertEqual(len(self.native.runs), 1)
        self.assertEqual(len(self.transport.calls), 1)

    def test_output_is_bounded_to_transport_limit(self):
        self.ingest(self.event())
        self.finish('R' * (MAX_OUTPUT_TEXT + 100))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 1)
        self.assertEqual(len(self.transport.calls[0]['text']), MAX_OUTPUT_TEXT)
        self.assertTrue(self.transport.calls[0]['text'].endswith('…'))

    def test_configuration_refuses_unbound_profile_and_missing_transport(self):
        bad = self.configuration()
        bad['slack_team_channels'][0]['profile_id'] = 'financeiro'
        self.assertRaises(ValueError, OfficeActions, bad, ':memory:', self.native,
                          self.transport, self.capabilities)
        self.assertRaises(ValueError, OfficeActions, self.config, ':memory:', self.native)
        missing_secret = self.configuration()
        del missing_secret['slack_signing_secrets']
        self.assertRaises(ValueError, OfficeActions, missing_secret, ':memory:', self.native,
                          self.transport, self.capabilities)


if __name__ == '__main__':
    unittest.main()
