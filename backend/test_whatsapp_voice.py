import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from backend import whatsapp_voice as voice
from backend.whatsapp_native_private import INBOUND_TEXT, PRIVATE_ROUTE


class CachedVoiceTests(unittest.TestCase):
    def test_only_regular_bounded_ogg_from_the_audio_cache_reaches_transcriber(self):
        with TemporaryDirectory() as root, patch.object(voice, 'transcribe', return_value='pedido') as stt:
            cache = Path(root) / 'audio'
            cache.mkdir()
            clip = cache / 'aud_1234567890ab.ogg'
            clip.write_bytes(b'OggSpretend-audio')
            self.assertEqual(voice.transcribe_cached_voice(str(clip), cache), 'pedido')

            other = Path(root) / clip.name
            other.write_bytes(b'OggSoutside-cache')
            symlink = cache / 'aud_fedcba098765.ogg'
            symlink.symlink_to(other)
            fifo = cache / 'aud_111111111111.ogg'
            os.mkfifo(fifo)
            oversized = cache / 'aud_222222222222.ogg'
            oversized.write_bytes(b'OggS' + b'x' * voice.MAX_AUDIO_BYTES)
            wrong_format = cache / 'aud_333333333333.ogg'
            wrong_format.write_bytes(b'RIFF')
            hardlink = cache / 'aud_444444444444.ogg'
            os.link(other, hardlink)
            for invalid in (other, symlink, fifo, oversized, wrong_format, hardlink, 'https://example.test/voice.ogg'):
                with self.subTest(invalid=invalid):
                    self.assertEqual(voice.transcribe_cached_voice(str(invalid), cache), '')
            stt.assert_called_once_with(b'OggSpretend-audio')


class AgendaVoiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        chat = '12025550123@s.whatsapp.net'
        self.data = dict(doersNativePrivate=True, chatId=chat, senderId=chat, messageId='fixture-voice',
                         body='', hasMedia=True, mediaType='ptt', nativeType='audioMessage', mime='audio/ogg',
                         mediaUrls=['/audio/aud_1234567890ab.ogg'], quotedMediaUrls=['/audio/quoted.ogg'])

    async def test_transcript_preserves_origin_without_media_or_sensitive_logs(self):
        adapter = AsyncMock()
        with patch.object(voice, 'transcribe_cached_voice', return_value='Marcar o projeto reservado') as stt:
            with self.assertLogs(voice.logger, 'INFO') as logs:
                result = await voice.prepare_agenda_voice(adapter, self.data, '/audio')
        self.assertEqual(result['body'], 'Marcar o projeto reservado')
        self.assertEqual(result['nativeType'], 'audioMessage')
        self.assertEqual(result['mediaUrls'], [])
        self.assertEqual(result['quotedMediaUrls'], [])
        self.assertFalse(result['hasMedia'])
        self.assertIn('origin=whatsapp_native_ptt success=True elapsed_ms=', logs.output[0])
        self.assertNotIn('projeto reservado', logs.output[0])
        self.assertNotIn('/audio', logs.output[0])
        self.assertNotIn(self.data['chatId'], logs.output[0])
        self.assertTrue(self.data['hasMedia'])
        stt.assert_called_once_with(self.data['mediaUrls'][0], '/audio')
        adapter.send.assert_not_awaited()

    async def test_empty_or_missing_voice_requests_text_on_the_existing_delivery_route(self):
        chat = self.data['chatId']

        async def send(destination, content, *, reply_to):
            self.assertEqual(PRIVATE_ROUTE.get(), (chat, chat))
            self.assertEqual(INBOUND_TEXT.get(), '')
            self.assertEqual(destination, chat)
            self.assertEqual(content, voice.VOICE_RETRY_TEXT)
            self.assertEqual(reply_to, self.data['messageId'])
            return type('Result', (), {'success': True})()

        adapter = AsyncMock()
        adapter.send.side_effect = send
        with patch.dict(os.environ, {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'}), \
                patch.object(voice, 'transcribe_cached_voice', return_value='') as stt:
            self.assertIsNone(await voice.prepare_agenda_voice(adapter, self.data, '/audio'))
            self.assertIsNone(await voice.prepare_agenda_voice(adapter, dict(self.data, mediaUrls=[]), '/audio'))
        stt.assert_called_once()
        self.assertEqual(adapter.send.await_count, 2)
        self.assertIsNone(PRIVATE_ROUTE.get())

    async def test_connection_voice_handoff_waits_for_the_managed_reply(self):
        adapter = AsyncMock()
        words = 'Fala Steve, quero conectar um novo Gmail com apelido teste iago'
        with patch.object(voice, 'transcribe_cached_voice', return_value=words), \
                patch('backend.whatsapp_native_private.request', return_value={'handled': True}) as broker:
            self.assertIsNone(await voice.prepare_agenda_voice(adapter, self.data, '/audio', connection_pilot=True))
        broker.assert_called_once_with('connection_event', self.data['chatId'], self.data['senderId'],
                                       message_id='fixture-voice', text=words)
        adapter.send.assert_not_awaited()

    async def test_connection_only_pilot_preserves_unrelated_native_voice(self):
        adapter = AsyncMock()
        with patch.object(voice, 'transcribe_cached_voice', return_value='Anote o prazo de amanhã'), \
                patch('backend.whatsapp_native_private.request', return_value={'handled': False}):
            result = await voice.prepare_agenda_voice(adapter, self.data, '/audio',
                                                     agenda_pilot=False, connection_pilot=True)
        self.assertIs(result, self.data)
        adapter.send.assert_not_awaited()

    async def test_uncertain_admission_does_not_replay_a_connection_in_hermes(self):
        adapter = AsyncMock()
        with patch.object(voice, 'transcribe_cached_voice', return_value='Conectar o Gmail'), \
                patch('backend.whatsapp_native_private.request', return_value={}):
            self.assertIsNone(await voice.prepare_agenda_voice(adapter, self.data, '/audio', connection_pilot=True))
        adapter.send.assert_awaited_once()
        self.assertEqual(adapter.send.await_args.args[0], self.data['chatId'])
