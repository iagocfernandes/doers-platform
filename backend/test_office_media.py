import base64
import contextlib
import errno
import hashlib
import io
import json
import os
import stat
import struct
import tempfile
import threading
import tracemalloc
import types
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.office_media import CHUNK_SIZE, MAX_FILE_SIZE, MAX_PARSED_JSON, OfficeMedia, validate_content
from backend.operations import BrokerError
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class OfficeMediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.config = {'bindings': [{'organization_id': org, 'agent_id': agent, 'profiles': ['default']}
                                    for org, agent in [(ORG_A, AGENT_A), (ORG_B, AGENT_A), (ORG_A, AGENT_B)]]}
        self.native = FakeNative()
        self.office = OfficeActions(self.config, self.path, native=self.native)

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    def request(self, operation, context=(ORG_A, AGENT_A, USER_A), **kwargs):
        return self.office.request(operation, *context[:2], actor_id=context[2], **kwargs)

    def begin(self, data=b'actual document', name='note.txt', mime='text/plain', **extra):
        body = {'filename': name, 'mime_type': mime, 'size_bytes': len(data),
                'sha256': hashlib.sha256(data).hexdigest(), 'idempotency_key': str(uuid4()), **extra}
        return body, self.request('office_media_begin', body=body)['attachment']['id']

    def upload(self, data=b'actual document', name='note.txt', mime='text/plain', **extra):
        body, attachment = self.begin(data, name, mime, **extra)
        for offset in range(0, len(data), CHUNK_SIZE):
            self.request('office_media_chunk', attachment_id=attachment, body={'offset': offset, 'data_base64': base64.b64encode(data[offset:offset + CHUNK_SIZE]).decode()})
        self.request('office_media_complete', attachment_id=attachment, body={})
        return attachment

    def create(self, attachment_ids=(), message='', **extra):
        body = {'kind': 'chat', 'profile_ids': ['default'], 'message': message,
                'attachment_ids': list(attachment_ids), 'idempotency_key': str(uuid4()), **extra}
        return body, self.request('office_create', body=body)

    def room(self, profile):
        self.office.media.rooms = Path(self.temp.name).resolve() / 'salas'
        folder = self.office.media.rooms / profile / 'disco/entregas'
        folder.mkdir(parents=True)
        (folder / '.ativa').touch()
        return folder

    def test_an_agent_with_a_room_receives_and_delivers_only_in_its_own_folder(self):
        inside, plain = 'agent-' + 'a' * 16, 'agent-' + 'b' * 16
        room = self.room(inside)
        self.office.bindings[(ORG_A, AGENT_A)] = frozenset(('default', inside, plain))
        self.office._refresh_profiles = lambda _context: None
        self.office.media.audio_python = self.office.media.audio_helper = '/opt/voz'
        self.create([self.upload()], 'Faça o PDF', profile_ids=[inside])
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        sent = self.native.calls[-1][4]
        self.assertIn(str(room / run['id'] / 'outbox'), sent['instructions'])
        self.assertIn('sala de trabalho', sent['instructions'])
        self.assertNotIn('/opt/voz', sent['instructions'] + sent['input'])
        self.assertEqual((next((room / run['id'] / 'inbox').iterdir())).read_text(), 'actual document')
        self.assertFalse((self.office.media.root / run['id']).exists())
        (room / run['id'] / 'outbox' / 'nota.md').write_text('# Pronto')
        self.native.complete('MEDIA:' + str(room / run['id'] / 'outbox' / 'nota.md'))
        self.office.tick()
        row = self.office.db.execute("SELECT * FROM office_media WHERE direction='outgoing'").fetchone()
        self.assertEqual((row['filename'], row['agent']), ('nota.md', AGENT_A))
        # Deleting looks in the rooms too, and never through a link.
        self.office.media.drop_copies([(run['id'], 'outbox', 'nota.md', row['sha256'])])
        self.assertFalse((room / run['id'] / 'outbox' / 'nota.md').exists())
        (room / 'elsewhere').mkdir()
        other = str(uuid4())
        (room / other).symlink_to(room / 'elsewhere')
        self.assertEqual(self.office.media.folders(other), [])
        self.assertEqual(self.office.media.folders(run['id']), [room / run['id']])

    def test_what_a_room_leaves_never_stops_the_answer_or_the_others(self):
        inside = 'agent-' + 'a' * 16
        room = self.room(inside)
        self.office.bindings[(ORG_A, AGENT_A)] = frozenset(('default', inside))
        self.office._refresh_profiles = lambda _context: None
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('[Content_Types].xml', 'x')
            archive.writestr('word/document.xml', 'x')
        broken = bytearray(buffer.getvalue())
        broken[broken.find(b'PK\x01\x02') + 6] = 99  # asks for a ZIP version that does not exist
        scandir, fchmod = os.scandir, os.fchmod

        def spoiled(outbox):
            (outbox / 'texto.docx').write_bytes(broken)
            (outbox / 'nota.md').write_text('# Pronto')

        def again(outbox):
            outbox.rmdir()
            outbox.mkdir()
            (outbox / 'nota.md').write_text('# Pronto')

        def link(outbox):
            outbox.rmdir()
            outbox.symlink_to(self.temp.name)

        @contextlib.contextmanager
        def not_utf8(folder):  # Linux gives names like this one; macOS cannot store them
            with scandir(folder) as entries:
                yield iter([types.SimpleNamespace(name=os.fsdecode(b'\xff.txt')), *entries])

        for leave, files in ((spoiled, ['nota.md']), (again, ['nota.md']), (link, [])):
            with self.subTest(leave.__name__):
                _, data = self.create(message='Faça', profile_ids=[inside])
                self.office.tick()
                run = self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?', (data['conversation_id'],)).fetchone()
                outbox = room / run['id'] / 'outbox'
                leave(outbox)
                made = outbox.stat().st_ino
                other = os.geteuid() + 1

                def fstat(descriptor, real=os.fstat, made=made, foreign=leave is again):
                    info = real(descriptor)
                    return types.SimpleNamespace(st_uid=other) if foreign and info.st_ino == made and stat.S_ISDIR(info.st_mode) else info

                def refuse(descriptor, mode, real=os.fstat, made=made, foreign=leave is again):
                    if foreign and real(descriptor).st_ino == made:
                        raise PermissionError(1, 'not the owner')
                    fchmod(descriptor, mode)
                self.native.complete('Pronto MEDIA:nota.md')
                with patch('os.scandir', not_utf8), patch('os.fstat', fstat), patch('os.fchmod', refuse):
                    self.office.tick()
                answer = self.request('office_get', conversation_id=data['conversation_id'])['conversations'][0]
                self.assertEqual((answer['runs'][0]['status'], answer['messages'][-1]['text']), ('completed', 'Pronto'))
                self.assertEqual([item['name'] for item in answer['messages'][-1].get('attachments') or []], files)
        # Even something nobody foresaw stays with the run that has it.
        _, bad = self.create(message='Primeira', profile_ids=[inside])
        _, good = self.create(message='Segunda')
        advance = self.office._advance

        def fail_one(run, stopping=False):
            if run['conversation'] == bad['conversation_id']:
                raise RuntimeError('unforeseen')
            return advance(run, stopping)
        with patch.object(self.office, '_advance', fail_one), self.assertRaises(RuntimeError):
            self.office.tick()
        started = dict(self.office.db.execute('SELECT conversation,native_run IS NOT NULL FROM office_runs').fetchall())
        self.assertEqual((started[bad['conversation_id']], started[good['conversation_id']]), (0, 1))

    def test_only_agents_made_by_the_panel_without_a_room_are_text_only(self):
        inside, plain, linked = ('agent-' + letter * 16 for letter in 'abc')
        room = self.room(inside)
        (self.office.media.rooms / linked).symlink_to(room.parent.parent)
        everyone = ('default', 'tobi', inside, plain, linked)
        self.assertEqual(self.office.media.text_only(everyone), [plain, linked])
        self.office.bindings[(ORG_A, AGENT_A)] = frozenset(('default', inside, plain))
        self.office._refresh_profiles = lambda _context: None
        self.create(message='Inclua a colega na apresentação')
        self.office.tick()
        context = json.loads(self.native.calls[-1][4]['instructions'].rsplit('\n', 1)[1])
        self.assertEqual(context['text_only_profile_ids'], [plain])
        (room / '.ativa').unlink()
        self.assertEqual(self.office.media.text_only((inside,)), [inside])

    def test_chunked_upload_resume_replay_checksum_and_durable_download(self):
        data = ('dados reais 😀\n' * 1500).encode()
        body, attachment = self.begin(data)
        self.assertEqual(self.request('office_media_begin', body=body)['attachment']['id'], attachment)
        first = {'offset': 0, 'data_base64': base64.b64encode(data[:CHUNK_SIZE]).decode()}
        for _ in range(2):
            self.assertEqual(self.request('office_media_chunk', attachment_id=attachment, body=first)['attachment']['received_bytes'], CHUNK_SIZE)
        for offset in range(CHUNK_SIZE, len(data), CHUNK_SIZE):
            self.request('office_media_chunk', attachment_id=attachment, body={'offset': offset, 'data_base64': base64.b64encode(data[offset:offset + CHUNK_SIZE]).decode()})
        done = self.request('office_media_complete', attachment_id=attachment, body={})
        self.assertEqual(done['attachment']['status'], 'ready')
        self.assertEqual(self.request('office_media_complete', attachment_id=attachment, body={}), done)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        received, offset = b'', 0
        while True:
            result = self.request('office_media_download', attachment_id=attachment, offset=offset)
            payload = base64.b64decode(result['data_base64'])
            self.assertLessEqual(len(payload), CHUNK_SIZE)
            received += payload
            offset = result['next_offset']
            if result['eof']:
                break
        self.assertEqual(received, data)
        self.assertEqual(base64.b64decode(self.request('office_media_download', attachment_id=attachment, offset=8190)['data_base64']), data[8190:8190 + CHUNK_SIZE])
        self.assertEqual(self.request('office_media_info', attachment_id=attachment)['attachment']['name'], 'note.txt')

    def test_owner_isolation_precedes_every_media_operation(self):
        attachment = self.upload()
        for context in [(ORG_A, AGENT_A, USER_B), (ORG_B, AGENT_A, USER_A), (ORG_A, AGENT_B, USER_A)]:
            for operation, kwargs in [
                ('office_media_info', {}), ('office_media_download', {'offset': 0}),
                ('office_media_chunk', {'body': {'offset': 0, 'data_base64': 'eA=='}}),
                ('office_media_complete', {'body': {}}), ('office_media_discard', {'body': {}})]:
                with self.assertRaises(BrokerError) as caught:
                    self.request(operation, context=context, attachment_id=attachment, **kwargs)
                self.assertEqual(caught.exception.status, 404)
            with self.assertRaises(BrokerError) as caught:
                self.request('office_create', context=context, body={
                    'kind': 'chat', 'profile_ids': ['default'], 'message': 'foreign', 'attachment_ids': [attachment], 'idempotency_key': str(uuid4())})
            self.assertEqual(caught.exception.status, 404)
        self.assertEqual(self.native.calls, [])

    def test_attach_once_replay_conversation_scope_and_snapshot_never_leak_paths(self):
        attachment = self.upload()
        body, created = self.create([attachment])
        identifier = created['conversation_id']
        self.assertEqual(created['conversations'][0]['messages'][0]['attachments'][0]['id'], attachment)
        self.assertTrue(created['capabilities']['media'])
        self.assertEqual(self.request('office_create', body=body)['conversation_id'], identifier)
        with self.assertRaises(BrokerError) as caught:
            self.create([attachment], message='reuse')
        self.assertEqual(caught.exception.code, 'media_already_attached')
        self.office.tick()
        admission = self.native.calls[-1][4]
        self.assertIn('actual', Path(next(iter((self.office.media.root / created['conversations'][0]['runs'][0]['id'] / 'inbox').iterdir()))).read_text())
        self.assertIn('tools.voice_mode.transcribe_recording', admission['input'])
        self.assertIn('/outbox', admission['instructions'])
        self.assertNotIn(str(self.office.media.root), json.dumps(self.request('office_list')))
        self.native.complete()
        self.office.tick()
        _, other = self.create(message='different conversation')
        scoped = self.upload(conversation_id=identifier)
        with self.assertRaises(BrokerError) as caught:
            self.request('office_message', conversation_id=other['conversation_id'], body={'message': '', 'attachment_ids': [scoped], 'idempotency_key': str(uuid4())})
        self.assertEqual(caught.exception.code, 'media_already_attached')
        self.assertEqual(self.request('office_media_info', attachment_id=scoped)['attachment']['status'], 'ready')
        with self.assertRaises(BrokerError) as caught:
            self.begin(conversation_id=str(uuid4()))
        self.assertEqual(caught.exception.status, 404)

    def test_native_images_use_supported_blocks_and_retries_keep_exact_body(self):
        image = b'\x89PNG\r\n\x1a\n' + b'fixture'
        attachment = self.upload(image, 'image.png', 'image/png')
        self.create([attachment], message='see image')
        self.native.lose_acceptance = True
        self.office.tick()
        initial = self.native.calls[-1]
        self.office.tick()
        retried = self.native.calls[-1]
        self.assertEqual(initial[4:], retried[4:])
        content = initial[4]['input'][0]['content']
        self.assertEqual(content[0]['type'], 'text')
        self.assertEqual(base64.b64decode(content[1]['image_url']['url'].split(',', 1)[1]), image)
        self.assertEqual(len(self.native.runs), 1)

    def test_valid_native_output_persists_once_audio_only_and_downloads_with_ownership(self):
        _, data = self.create(message='respond in audio')
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        _, outbox = self.office.media.run_directories(run['id'])
        audio = io.BytesIO()
        with wave.open(audio, 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', 100) * 160)
        payload = audio.getvalue()
        (outbox / 'answer.wav').write_bytes(payload)
        self.native.complete('MEDIA:' + str(outbox / 'answer.wav'))
        self.office.tick()
        self.office.tick()
        conversation = self.request('office_get', conversation_id=data['conversation_id'])['conversations'][0]
        answer = conversation['messages'][-1]
        self.assertEqual(answer['text'], '')
        self.assertEqual(len(answer['attachments']), 1)
        self.assertEqual(answer['attachments'][0]['direction'], 'outgoing')
        self.assertNotIn(str(self.office.media.root), json.dumps(conversation))
        attachment = answer['attachments'][0]['id']
        self.assertEqual(base64.b64decode(self.request('office_media_download', attachment_id=attachment, offset=0)['data_base64']), payload)
        for context in [(ORG_A, AGENT_A, USER_B), (ORG_B, AGENT_A, USER_A), (ORG_A, AGENT_B, USER_A)]:
            with self.assertRaises(BrokerError) as caught:
                self.request('office_media_download', context=context, attachment_id=attachment, offset=0)
            self.assertEqual(caught.exception.status, 404)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(len(self.request('office_get', conversation_id=data['conversation_id'])['conversations'][0]['messages'][-1]['attachments']), 1)

    def test_native_output_rejects_outside_paths_symlinks_hardlinks_and_bad_types(self):
        _, created = self.create(message='deliver file')
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        _, outbox = self.office.media.run_directories(run['id'])
        outside = Path(self.temp.name) / 'outside.txt'
        outside.write_text('private credential')
        (outbox / 'symlink.txt').symlink_to(outside)
        os.link(outside, outbox / 'hardlink.txt')
        (outbox / 'script.svg').write_text('<svg/>')
        (outbox / 'fake.pdf').write_text('not PDF')
        (outbox / 'directory.txt').mkdir()
        self.native.complete('Output MEDIA:' + str(outside) + ' MEDIA:' + str(outbox / 'symlink.txt'))
        self.office.tick()
        conversation = self.request('office_get', conversation_id=created['conversation_id'])['conversations'][0]
        self.assertEqual(conversation['messages'][-1]['attachments'], [])
        self.assertNotIn('outside.txt', conversation['messages'][-1]['text'])
        self.assertNotIn('credential', json.dumps(conversation))
        self.assertEqual(conversation['messages'][-1]['refused_files'], [
            {'name': 'symlink.txt', 'reason': 'unreadable'}, {'name': 'outside.txt', 'reason': 'outside'}])

    def deliver(self, files, text):
        """One answer that saves these files; {out} in the text is the delivery folder."""
        _, created = self.create(message='deliver file')
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        _, outbox = self.office.media.run_directories(run['id'])
        for name, data in files.items():
            (outbox / name).write_bytes(data)
        self.native.complete(text.replace('{out}', str(outbox)))
        self.office.tick()
        return self.request('office_get', conversation_id=created['conversation_id'])['conversations'][0]['messages'][-1]

    def test_what_does_not_arrive_is_told_with_the_reason(self):
        files = {f'{index}.txt': b'x' for index in range(6)} | {'site.zip': b'PK', 'rascunho.py': b'x'}
        named = ' '.join(f'MEDIA:{{out}}/{index}.txt' for index in range(6))
        answer = self.deliver(files, f'Pronto. MEDIA:{{out}}/site.zip, {named} e o vídeo em MEDIA:/tmp/filme.mov, como 1.txt.')
        self.assertEqual([item['name'] for item in answer['attachments']], [f'{index}.txt' for index in range(5)])
        # A script the agent only used on the way is not a delivery, so it is not mentioned.
        self.assertEqual(answer['refused_files'], [{'name': 'site.zip', 'reason': 'type'}, {'name': '5.txt', 'reason': 'count'},
                                                   {'name': 'filme.mov', 'reason': 'outside'}])
        self.assertNotIn('/tmp', json.dumps(answer))

    def test_drafts_never_take_the_place_of_the_delivery_nor_become_news(self):
        files = {f'rascunho{index}.txt': b'x' for index in range(1, 8)} | {'log.txt': b'', 'z_relatorio.txt': b'x'}
        answer = self.deliver(files, 'Pronto. MEDIA:{out}/z_relatorio.txt')
        self.assertIn('z_relatorio.txt', [item['name'] for item in answer['attachments']])
        self.assertNotIn('refused_files', answer)

    def test_name_with_spaces_and_a_path_quoted_as_code_are_not_missing_files(self):
        answer = self.deliver({'ata.v2 final.txt': b'x', 'ata.txt': b'x'}, 'Pronto. MEDIA:{out}/ata.v2 final.txt\nEu escrevo `MEDIA:/caminho/arquivo.pdf`:\n```\nMEDIA:/x/outro.pdf\n```')
        self.assertEqual(answer['attachments'][0]['name'], 'ata.v2 final.txt')
        self.assertNotIn('refused_files', answer)

    def test_file_beyond_the_limits_says_which_limit(self):
        with patch('backend.office_media.MAX_FILE_SIZE', 10):
            answer = self.deliver({'a.txt': b'x' * 6, 'b.txt': b'x' * 6, 'c.txt': b'x' * 4}, 'MEDIA:{out}/a.txt MEDIA:{out}/b.txt MEDIA:{out}/c.txt')
        self.assertEqual([item['name'] for item in answer['attachments']], ['a.txt', 'c.txt'])
        self.assertEqual(answer['refused_files'], [{'name': 'b.txt', 'reason': 'size'}])

    def test_full_storage_is_told_and_an_answer_with_only_a_refusal_still_appears(self):
        with patch('backend.office_media.MAX_ACTOR_BYTES', 3):
            answer = self.deliver({'a.txt': b'x' * 6}, 'MEDIA:"{out}/a.txt"')
        self.assertEqual((answer['text'], answer['attachments']), ('', []))
        self.assertEqual(answer['refused_files'], [{'name': 'a.txt', 'reason': 'space'}])

    def test_delivery_that_arrives_carries_no_notice(self):
        answer = self.deliver({'relatório final.md': b'# oi'}, 'Pronto (MEDIA:"{out}/relatório final.md").')
        self.assertEqual([item['name'] for item in answer['attachments']], ['relatório final.md'])
        self.assertNotIn('refused_files', answer)

    def test_invalid_uploads_offsets_hashes_quotas_and_type_confusion_fail_closed(self):
        for name, mime in [('../secret.txt', 'text/plain'), ('nested\\secret.txt', 'text/plain'), ('script.svg', 'image/svg+xml'), ('run.exe', 'application/octet-stream'), ('note.txt', 'text/html')]:
            with self.assertRaises(BrokerError):
                self.begin(name=name, mime=mime)
        body, attachment = self.begin(b'ab')
        with self.assertRaises(BrokerError) as caught:
            self.request('office_media_begin', body=body | {'filename': 'changed.txt'})
        self.assertEqual(caught.exception.code, 'idempotency_conflict')
        for change in [{'offset': 1, 'data_base64': 'Yg=='}, {'offset': 0, 'data_base64': '!'}, {'offset': True, 'data_base64': 'Yg=='}]:
            with self.assertRaises(BrokerError):
                self.request('office_media_chunk', attachment_id=attachment, body=change)
        with self.assertRaises(BrokerError) as caught:
            self.request('office_media_complete', attachment_id=attachment, body={})
        self.assertEqual(caught.exception.code, 'media_incomplete')
        self.request('office_media_chunk', attachment_id=attachment, body={'offset': 0, 'data_base64': 'YWE='})
        with self.assertRaises(BrokerError) as caught:
            self.request('office_media_complete', attachment_id=attachment, body={})
        self.assertEqual(caught.exception.code, 'media_checksum_mismatch')
        with self.assertRaises(BrokerError):
            self.upload(b'not pdf', 'file.pdf', 'application/pdf')
        with self.assertRaises(BrokerError) as caught:
            self.begin(size_bytes=MAX_FILE_SIZE + 1)
        self.assertEqual(caught.exception.status, 413)
        with patch('backend.office_media.MAX_ACTOR_BYTES', 2):
            with self.assertRaises(BrokerError) as caught:
                self.begin(b'actor over quota')
            self.assertEqual(caught.exception.status, 429)
        with patch('backend.office_media.MAX_ORGANIZATION_BYTES', 2):
            with self.assertRaises(BrokerError) as caught:
                self.begin(b'organization over quota')
            self.assertEqual(caught.exception.status, 429)

    def test_discard_is_idempotent_releases_quota_and_cannot_delete_attached_files(self):
        attachment = self.upload()
        for _ in range(2):
            self.assertEqual(self.request('office_media_discard', attachment_id=attachment, body={}), {'discarded': True})
        with self.assertRaises(BrokerError):
            self.create([attachment], message='discarded')
        with patch('backend.office_media.MAX_ACTOR_BYTES', 20):
            replacement = self.upload(b'replacement')
        self.create([replacement], message='attached')
        with self.assertRaises(BrokerError) as caught:
            self.request('office_media_discard', attachment_id=replacement, body={})
        self.assertEqual(caught.exception.code, 'media_already_attached')
        self.assertEqual(base64.b64decode(self.request('office_media_download', attachment_id=replacement)['data_base64']), b'replacement')

    def test_large_images_fall_back_to_private_paths_under_native_body_limit(self):
        payload = b'\x89PNG\r\n\x1a\n' + b'x' * (7 * 1024 * 1024)
        attachment = self.upload(payload, 'large.png', 'image/png')
        _, created = self.create([attachment], message='analyze')
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        content, _ = self.office.media.native_input(run)
        self.assertIsInstance(content, str)
        self.assertIn('"path":', content)
        self.assertLess(len(json.dumps({'input': content}).encode()), 9_000_000)

    def test_audio_helper_commands_are_profile_scoped_and_paths_are_hidden(self):
        self.office.media.audio_python = '/private/runtime/python'
        self.office.media.audio_helper = '/private/runtime/helper.py'
        attachment = self.upload(b'OggSfixture', 'recording.ogg', 'audio/ogg')
        self.create([attachment], message='process audio')
        self.office.tick()
        body = self.native.calls[-1][4]
        self.assertIn('--profile default --media-root', body['input'])
        self.assertIn(' transcribe <path', body['input'])
        self.assertIn(' speak --text', body['instructions'])
        private = body['instructions']
        safe = self.office.media.public_text(private)
        self.assertNotIn('/private/runtime/', safe)
        self.assertNotIn(str(self.office.media.root), safe)

    def test_office_voice_provider_override_applies_only_to_speak_and_is_optional(self):
        self.office.db.close()
        audio_config = self.config | {'audio_python': '/private/runtime/python',
                                     'audio_helper': '/private/runtime/helper.py', 'audio_tts_provider': 'edge'}
        self.office = OfficeActions(audio_config, self.path, native=self.native)
        attachment = self.upload(b'OggSfixture', 'recording.ogg', 'audio/ogg')
        self.create([attachment], message='reply in audio')
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        text, instructions = self.office.media.native_input(run)
        self.assertIn(' speak --provider edge --text', instructions)
        self.assertIn('Edge autorizado para voz no Office', instructions)
        self.assertIn(' transcribe <path', text)
        self.assertNotIn('--provider', text)
        self.office.media.audio_tts_provider = None
        text, instructions = self.office.media.native_input(run)
        self.assertIn(' speak --text', instructions)
        self.assertIn('provedor nativo configurado', instructions)
        self.assertNotIn('--provider', instructions)
        self.assertNotIn('--provider', text)
        with self.assertRaises(ValueError):
            OfficeMedia(self.office.db, audio_tts_provider='external-provider')

    def test_concurrent_attach_and_discard_preserve_all_or_nothing_ownership(self):
        attachment = self.upload()
        gate = threading.Barrier(3)
        outcomes = []
        def attach():
            gate.wait()
            try:
                self.create([attachment], message='consume once')
                outcomes.append('attached')
            except BrokerError as exc:
                outcomes.append(('attach', exc.code))
        def discard():
            gate.wait()
            try:
                self.request('office_media_discard', attachment_id=attachment, body={})
                outcomes.append('discarded')
            except BrokerError as exc:
                outcomes.append(('discard', exc.code))
        workers = [threading.Thread(target=attach), threading.Thread(target=discard)]
        for worker in workers:
            worker.start()
        gate.wait()
        for worker in workers:
            worker.join(5)
            self.assertFalse(worker.is_alive())
        self.assertEqual(len(outcomes), 2)
        state = self.request('office_media_info', attachment_id=attachment)['attachment']['status']
        self.assertIn(state, ['attached', 'discarded'])
        if state == 'attached':
            self.assertIn('attached', outcomes)
            self.assertIn(('discard', 'media_already_attached'), outcomes)
            self.assertEqual(base64.b64decode(self.request('office_media_download', attachment_id=attachment)['data_base64']), b'actual document')
        else:
            self.assertIn('discarded', outcomes)
            self.assertIn(('attach', 'media_already_attached'), outcomes)
            self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 0)

    def test_symlinked_run_directory_or_retry_input_never_reads_external_files(self):
        attachment = self.upload()
        self.create([attachment], message='safe')
        self.native.lose_acceptance = True
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        inbox, outbox = self.office.media.run_directories(run['id'])
        staged = next(inbox.iterdir())
        staged.unlink()
        outside = Path(self.temp.name) / 'private.txt'
        outside.write_text('outside secret')
        staged.symlink_to(outside)
        calls = len(self.native.calls)
        self.office.tick()
        self.assertEqual(len(self.native.calls), calls)
        self.assertEqual(self.office.db.execute('SELECT error FROM office_runs').fetchone()[0], 'native_office_unavailable')
        staged.unlink()
        outbox.rmdir()
        outbox.symlink_to(Path(self.temp.name), target_is_directory=True)
        with self.assertRaises(BrokerError):
            self.office.media.run_directories(run['id'])
        self.assertNotIn('outside secret', json.dumps(self.request('office_list')))

    def test_native_payload_size_rejection_is_terminal_and_not_retried(self):
        self.create(message='test rejection')
        with patch.object(self.native, 'request', side_effect=BrokerError('native_office_rejected', 413)) as transport:
            self.office.tick()
            self.office.tick()
            self.assertEqual(transport.call_count, 1)
        result = self.request('office_list')['conversations'][0]
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['runs'][0]['error_code'], 'native_office_rejected')

    def test_checking_a_file_never_takes_much_more_memory_than_the_file(self):
        entry = struct.pack('<4s4B4HL2L5H2L', b'PK\x01\x02', 20, 0, 20, 0, 0, 0, 0, 33, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0) + b'a'
        count = (MAX_FILE_SIZE - 100) // len(entry)
        directory = entry * count
        crowded = (directory + struct.pack('<4sQ2H2L4Q', b'PK\x06\x06', 44, 45, 45, 0, 0, count, count, len(directory), 0) +
                   struct.pack('<4sLQL', b'PK\x06\x07', 0, len(directory), 1) +
                   struct.pack('<4s4H2LH', b'PK\x05\x06', 0, 0, 65535, 65535, 0xffffffff, 0xffffffff, 0))
        for name, data, accepted in (('a.json', b'[' + b'[],' * ((MAX_FILE_SIZE - 8) // 3) + b'0]', True),
                                     ('b.json', b'[' + b'[],' * (MAX_PARSED_JSON // 3 - 2) + b'0]', True),
                                     ('a.txt', ('😀' + 'x' * 100).encode() * (MAX_FILE_SIZE // 104), True),
                                     ('a.docx', crowded, False)):
            with self.subTest(name):
                self.assertLessEqual(len(data), MAX_FILE_SIZE)
                tracemalloc.start()
                try:
                    with contextlib.nullcontext() if accepted else self.assertRaises(BrokerError):
                        validate_content(name, data)
                    self.assertLess(tracemalloc.get_traced_memory()[1], 48 * 1024 * 1024)
                finally:
                    tracemalloc.stop()
        for data in (b'{"a":', b'\xff', b'[1]\x00', b' ' * MAX_PARSED_JSON + b'\xe2\x82'):
            with self.assertRaises(BrokerError):
                validate_content('a.json', data)
        validate_content('a.json', b'\xef\xbb\xbf{"a": 1}')

    def test_a_full_room_tells_the_person_instead_of_waiting(self):
        inside = 'agent-' + 'a' * 16
        room = self.room(inside)
        self.office.bindings[(ORG_A, AGENT_A)] = frozenset(('default', inside))
        self.office._refresh_profiles = lambda _context: None
        mkdir = os.mkdir

        def full(name, mode=0o777, *, dir_fd=None):
            raise OSError(errno.ENOSPC, 'full')

        def status(profile):
            _, data = self.create(message='Olá', profile_ids=[profile])
            with patch('os.mkdir', full):
                self.office.tick()
            run = self.request('office_get', conversation_id=data['conversation_id'])['conversations'][0]['runs'][0]
            return run['status'], run['error_code']
        self.assertEqual(status(inside), ('failed', 'agent_room_full'))
        self.assertEqual(self.native.calls, [])
        # The server's own disk is another matter: the request is kept and tried again.
        self.assertEqual(status('default'), ('queued', 'native_office_unavailable'))
        self.assertIs(os.mkdir, mkdir)
        # An attachment that no longer fits ends the same way.
        _, data = self.create([self.upload()], 'Leia', profile_ids=[inside])
        with patch('os.fsync', side_effect=OSError(errno.ENOSPC, 'full')):
            self.office.tick()
        run = self.request('office_get', conversation_id=data['conversation_id'])['conversations'][0]['runs'][0]
        self.assertEqual((run['status'], run['error_code']), ('failed', 'agent_room_full'))
        self.assertTrue(room.is_dir())

    def test_office_documents_are_containers_without_path_traversal(self):
        for name, prefix in [('file.docx', 'word/'), ('file.xlsx', 'xl/'), ('file.pptx', 'ppt/')]:
            for unsafe in [False, True]:
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, 'w') as archive:
                    archive.writestr('[Content_Types].xml', '<types/>')
                    archive.writestr(prefix + 'document.xml', '<document/>')
                    if unsafe:
                        archive.writestr('../escaped', 'no')
                if unsafe:
                    with self.assertRaises(BrokerError):
                        validate_content(name, buffer.getvalue())
                else:
                    validate_content(name, buffer.getvalue())


if __name__ == '__main__':
    unittest.main()
