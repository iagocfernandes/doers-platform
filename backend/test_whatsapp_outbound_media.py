import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from backend import whatsapp_native_private as native
from backend import whatsapp_outbound_media as media
from backend.connected_read_catalog import GUSTAVO_ORG
from backend.operations import BrokerError
from backend.whatsapp_access import AccessStore, initial_policy
from backend.whatsapp_access_broker import AccessController
from backend.whatsapp_public_chat import PublicAccessDenied

DM = '551100009999@s.whatsapp.net'
GROUP = '120363000000000@g.us'


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.store = AccessStore(':memory:', (GUSTAVO_ORG, str(uuid4()), 'default'))
        self.addCleanup(self.store.db.close)
        self.person = self.store.observe('person', DM)
        group = self.store.observe('group', GROUP)
        self.policy = initial_policy()
        self.policy['people'] = [dict(person_id=self.person, name='Ana', role='member', enabled=True,
            resources=[], can_create_tasks=False, can_update_tasks=False, can_send=False, destinations=[])]
        self.policy['groups'] = [dict(group_id=group, alias='time', enabled=True, trigger='either', scope='public',
            resources=[], react=False, typing=False, observe=False, send=False)]
        self.save()
        self.bridge = Mock(side_effect=self.receive_file)
        self.controller = AccessController(self.store, None, bridge=self.bridge, managed=True)
        self.sent = []

    def save(self):
        self.store.save(dict(revision=str(self.store.state()[0]), idempotency_key=str(uuid4()), policy=self.policy),
                        str(uuid4()), set())

    def ctx(self, chat):
        return self.store.decide(self.person, chat, chat == GROUP)

    def receive_file(self, method, path, upload, ticket=None):
        self.assertEqual((method, path), ('POST', '/doers/media'))
        self.assertTrue(self.store.authorize_ticket(ticket, upload.chat, 'media'))
        self.assertFalse(self.store.authorize_ticket(ticket, upload.chat, 'media'))
        self.sent.append((upload.chat, upload.name, upload.data))
        return {'success': True, 'messageId': 'confirmed'}

    def test_confirmed_binary_to_enabled_dm_and_group(self):
        for chat in (DM, GROUP):
            with self.subTest(chat=chat):
                result = self.controller.deliver_document(self.ctx(chat), b'\x00\xff', 'arquivo.formato-novo')
                self.assertEqual(result['messageId'], 'confirmed')
                self.assertEqual(self.sent[-1], (chat, 'arquivo.formato-novo', b'\x00\xff'))
        self.bridge.side_effect = None
        self.bridge.return_value = {'success': True}
        with self.assertRaises(BrokerError) as caught:
            self.controller.deliver_document(self.ctx(DM), b'example', 'recibo.pdf')
        self.assertEqual(caught.exception.code, 'policy_delivery_unconfirmed')

    def test_tickets_reject_other_origin_resource_role_and_revoked_grants(self):
        ctx = self.ctx(GROUP)
        for target in (DM, '120363000000001@g.us'):
            with self.assertRaises(BrokerError):
                self.store.ticket(ctx, target, 'media')
        token = self.store.ticket(ctx, GROUP, 'media')
        self.assertFalse(self.store.authorize_ticket(token, DM, 'media'))
        self.assertFalse(self.store.authorize_ticket(token, GROUP, 'message'))
        denied = self.store.ticket(ctx, GROUP, 'media', resources=(str(uuid4()),))
        self.assertFalse(self.store.authorize_ticket(denied, GROUP, 'media'))
        self.policy['groups'][0]['enabled'] = False
        self.save()
        self.assertFalse(self.store.authorize_ticket(token, GROUP, 'media'))
        with self.assertRaises(PublicAccessDenied):
            self.controller.deliver_document(ctx, b'secret', 'revogado.txt')
        self.policy['people'][0]['role'] = 'visitor'
        self.save()
        with self.assertRaises(BrokerError):
            self.controller.deliver_document(self.ctx(DM), b'secret', 'negado.txt')
        self.bridge.assert_not_called()

    def test_group_turn_exposes_file_tool_and_sends_original_bytes_once(self):
        def factory(*, actions, authorize):
            def reply(message, history, context):
                self.assertIn(media.TOOL, context['capabilities'])
                args = dict(filename='anotação.odt', encoding='base64', content='AP8=')
                for _ in range(2):
                    self.assertTrue(actions[media.TOOL](args, context)['enviado'])
                return ''
            return SimpleNamespace(reply=reply)
        self.controller.responder_factory = factory
        event = dict(message_id='A', sender_id=DM, chat_id=GROUP, text='Envie o arquivo',
                     mentioned_ids=[], bot_ids=[], reply_to_bot=True, from_me=False, is_group=True,
                     group_name='', has_media=False)
        self.controller.ingress(event)
        self.controller.process(self.controller.events.get_nowait())
        self.assertEqual(self.sent, [(GROUP, 'anotação.odt', b'\x00\xff')])

    def test_native_media_reads_only_regular_file_in_this_outbox(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(media, 'OUTBOX', Path(tmp).resolve() / 'out'):
            path = media.outbox(DM) / 'ilustração.png'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'PNG fixture')
            source = dict(chatId=DM, filePath=str(path), mediaType='image')
            upload = media.read_outbox(DM, source)
            self.assertEqual(upload.headers('ticket')['X-Doers-Mime'], 'image/png')
            self.assertEqual(upload.data, b'PNG fixture')
            outside = Path(tmp) / 'fixture.secret'
            outside.write_text('blocked')
            link = path.parent / 'alias.txt'
            link.symlink_to(outside)
            for candidate in (outside, link, path.parent / '..' / 'other' / 'x'):
                with self.subTest(path=candidate), self.assertRaises((OSError, ValueError)):
                    media.read_outbox(DM, dict(source, filePath=str(candidate)))
            with self.assertRaises(ValueError):
                media.read_outbox('551100000001@s.whatsapp.net', source)
            with self.assertRaises(ValueError):
                media.read_outbox(DM, dict(source, fileName='../out.png'))
            link.unlink()
            link.hardlink_to(outside)
            with self.assertRaises(ValueError):
                media.read_outbox(DM, dict(source, filePath=str(link)))

    def test_native_post_uses_media_ticket_and_never_sends_path(self):
        async def exercise():
            upload = media.MediaUpload(DM, b'payload', 'relatório.epub')
            wire = []
            @asynccontextmanager
            async def post(url, **kwargs):
                wire.append((url, kwargs))
                yield SimpleNamespace(status=200)
            adapter = SimpleNamespace(_http_session=SimpleNamespace(post=post), _bridge_url=lambda p: '/' + p)
            source = {'chatId': DM, 'filePath': '/an/example', 'mediaType': 'document'}
            with patch.object(native, 'enabled', return_value=True), patch.object(native, 'request',
                    return_value={'ticket': 'cap'}) as ticket, patch.object(native, 'read_outbox', return_value=upload) as read:
                with self.assertRaises(PermissionError):
                    async with native.bridge_post(adapter, 'send-media', 120, json=source):
                        pass
                with native.delivery_route(dict(doersNativePrivate=True, chatId=DM, senderId=DM)):
                    with self.assertRaises(PermissionError):
                        async with native.bridge_post(adapter, 'send-media', 120, json=dict(source, chatId=GROUP)):
                            pass
                    read.assert_not_called()
                    async with native.bridge_post(adapter, 'send-media', 120, json=source) as response:
                        self.assertEqual(response.status, 200)
            ticket.assert_called_once_with('ticket', DM, DM, kind='media')
            self.assertEqual(wire[0][0], '/doers/media')
            self.assertEqual(wire[0][1]['data'], b'payload')
            self.assertNotIn('filePath', str(wire))
        with patch.dict(sys.modules, {'aiohttp': SimpleNamespace(ClientTimeout=lambda **kw: kw)}):
            asyncio.run(exercise())
