"""PDF task storage, document authorization and explicit native inputs."""
import base64
import hashlib
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.office_media import MAX_FILE_SIZE, CHUNK_SIZE
from backend.work_document import document
from backend import test_office_work_deliveries as fixtures
from backend import test_work_api as api_fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


def file_document(file_id):
    return {'type': 'doc', 'content': [{'type': 'fileAttachment', 'attrs': {'attachmentId': file_id}}]}


class WorkFilesTests(unittest.TestCase):
    setUp = fixtures.WorkDeliveryTests.setUp
    tearDown = fixtures.WorkDeliveryTests.tearDown
    request = fixtures.WorkDeliveryTests.request
    create = fixtures.WorkDeliveryTests.create
    item = fixtures.WorkDeliveryTests.item
    execute = fixtures.WorkDeliveryTests.execute
    restart = fixtures.WorkDeliveryTests.restart
    assert_error = fixtures.WorkDeliveryTests.assert_error
    comment_body = fixtures.WorkDeliveryTests.comment_body

    def begin(self, task, data=b'%PDF-1.7\nTest document\n%%EOF', **extra):
        body = {'filename': 'meu.pdf', 'mime_type': 'application/pdf', 'size_bytes': len(data),
                'sha256': hashlib.sha256(data).hexdigest(), 'idempotency_key': str(uuid4())} | extra
        return body, self.request('files_begin', work_id=task['id'], body=body)['file']

    def chunks(self, task, file_id, data, start=0):
        result = None
        for offset in range(start, len(data), CHUNK_SIZE):
            result = self.request('file_chunk', work_id=task['id'], file_id=file_id,
                body={'offset': offset, 'data_base64': base64.b64encode(data[offset:offset + CHUNK_SIZE]).decode()})
        return result

    def upload(self, task, data=b'%PDF-1.7\nTest document\n%%EOF', **extra):
        body, file = self.begin(task, data, **extra)
        self.chunks(task, file['id'], data)
        return self.request('file_complete', work_id=task['id'], file_id=file['id'], body={})['file']

    def save_doc(self, task, value):
        return self.request('update', work_id=task['id'], body={'document': value,
            'expected_revision': task['revision'], 'idempotency_key': str(uuid4())})['item']

    def test_finalized_pdf_shared_by_task_but_never_available_as_private_chat_media(self):
        task = self.create()
        file = self.upload(task)
        self.assertEqual(file['status'], 'attached')
        self.assertEqual(file['uploaded_by'], USER_A)
        self.assertTrue(file['finalized_at'])
        shared = self.office.request('office_work_files_list', ORG_A, AGENT_A, actor_id=USER_B, work_id=task['id'])
        self.assertEqual(shared['files'], [file])
        downloaded = self.office.request('office_work_file_download', ORG_A, AGENT_A, actor_id=USER_B,
            work_id=task['id'], attachment_id=file['id'])
        self.assertTrue(base64.b64decode(downloaded['data_base64']).startswith(b'%PDF-'))
        self.assert_error('not_found', self.office.request, 'office_media_download', ORG_A, AGENT_A,
            actor_id=USER_A, attachment_id=file['id'])
        self.assert_error('not_found', self.office.media.validate_ids, (ORG_A, AGENT_A, USER_A), [file['id']])
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 0)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0], 0)

    def test_interrupted_upload_resumes_across_restart_and_complete_is_idempotent_immutable(self):
        task = self.create()
        data = b'%PDF-1.7\n' + b'a' * 19000
        body, file = self.begin(task, data)
        chunk = {'offset': 0, 'data_base64': base64.b64encode(data[:CHUNK_SIZE]).decode()}
        self.request('file_chunk', work_id=task['id'], file_id=file['id'], body=chunk)
        self.assert_error('media_incomplete', self.request, 'file_complete', work_id=task['id'], file_id=file['id'], body={})
        self.assert_error('media_incomplete', self.request, 'file_download', work_id=task['id'], attachment_id=file['id'])
        self.restart()
        replay = self.request('files_begin', work_id=task['id'], body=body)['file']
        self.assertEqual(replay['id'], file['id'])
        self.assertEqual(replay['received_bytes'], CHUNK_SIZE)
        self.request('file_chunk', work_id=task['id'], file_id=file['id'], body=chunk)
        self.chunks(task, file['id'], data, start=CHUNK_SIZE)
        complete = self.request('file_complete', work_id=task['id'], file_id=file['id'], body={})
        before = self.office.db.total_changes
        self.assertEqual(self.request('file_complete', work_id=task['id'], file_id=file['id'], body={}), complete)
        self.assertEqual(self.office.db.total_changes, before)
        self.assert_error('idempotency_conflict', self.request, 'file_chunk', work_id=task['id'], file_id=file['id'], body=chunk | {'data_base64': base64.b64encode(b'b' * CHUNK_SIZE).decode()})
        self.assert_error('media_already_attached', self.request, 'file_discard', work_id=task['id'], file_id=file['id'], body={})
        content, offset = b'', 0
        while offset < len(data):
            part = self.request('file_download', work_id=task['id'], attachment_id=file['id'], offset=offset)
            content += base64.b64decode(part['data_base64'])
            offset = part['next_offset']
        self.assertEqual(content, data)

    def test_pending_upload_is_private_to_uploader_and_foreign_task_and_org_are_rejected(self):
        task = self.create()
        _, file = self.begin(task)
        for operation, extras in [('office_work_file_info', {}), ('office_work_file_chunk', {'body': {'offset': 0, 'data_base64': 'YQ=='}}),
                                  ('office_work_file_complete', {'body': {}}), ('office_work_file_discard', {'body': {}})]:
            self.assert_error('not_found', self.office.request, operation, ORG_A, AGENT_A, actor_id=USER_B,
                work_id=task['id'], file_id=file['id'], **extras)
        other = self.create()
        self.assert_error('not_found', self.request, 'file_info', work_id=other['id'], file_id=file['id'])
        self.assert_error('not_found', self.office.request, 'office_work_files_list', ORG_B, AGENT_B, actor_id=USER_A, work_id=task['id'])
        self.assertEqual(self.request('files_list', work_id=task['id'])['files'], [])
        self.request('file_discard', work_id=task['id'], file_id=file['id'], body={})
        self.assert_error('media_incomplete', self.request, 'file_complete', work_id=task['id'], file_id=file['id'], body={})

    def test_pdf_header_hash_mime_size_and_chunk_boundaries_are_validated(self):
        task = self.create()
        self.assert_error('unsupported_media_type', self.begin, task, filename='script.txt', mime_type='text/plain')
        self.assert_error('invalid_media', self.begin, task, filename='../secret.pdf')
        self.assert_error('media_size_limit', self.begin, task, size_bytes=MAX_FILE_SIZE + 1)
        for data, sha, expected in [(b'%PDF-test', '0' * 64, 'media_checksum_mismatch'),
                                    (b'<html>unsafe</html>', None, 'invalid_media_content')]:
            _, file = self.begin(task, data, **({'sha256': sha} if sha else {}))
            self.assert_error('media_offset_conflict', self.request, 'file_chunk', work_id=task['id'], file_id=file['id'],
                body={'offset': 1, 'data_base64': 'YQ=='})
            self.chunks(task, file['id'], data)
            self.assert_error(expected, self.request, 'file_complete', work_id=task['id'], file_id=file['id'], body={})
        _, file = self.begin(task, b'x' * (CHUNK_SIZE + 1))
        self.assert_error('media_size_limit', self.request, 'file_chunk', work_id=task['id'], file_id=file['id'],
            body={'offset': 0, 'data_base64': base64.b64encode(b'x' * (CHUNK_SIZE + 1)).decode()})

    def test_document_accepts_only_canonical_finalized_refs_from_exact_task(self):
        task = self.create()
        _, pending = self.begin(task)
        self.assert_error('media_incomplete', self.save_doc, task, file_document(pending['id']))
        file = self.upload(task)
        updated = self.save_doc(task, file_document(file['id']))
        self.assertEqual(updated['document'], file_document(file['id']))
        other = self.create()
        self.assert_error('not_found', self.save_doc, other, file_document(file['id']))
        self.assert_error('not_found', self.create, document=file_document(file['id']))
        for node in [{'type': 'fileAttachment', 'attrs': {'attachmentId': ''}},
                     {'type': 'fileAttachment', 'attrs': {'attachmentId': 'https://private.example/x.pdf'}},
                     {'type': 'fileAttachment', 'attrs': {'attachmentId': file['id'], 'src': 'file:///private.pdf'}},
                     {'type': 'fileAttachment'}, {'type': 'fileAttachment', 'attrs': {'attachmentId': file['id']}, 'content': []}]:
            self.assert_error('invalid_change', document, {'type': 'doc', 'content': [node]})

    def test_native_execution_and_review_receive_only_document_files_and_snapshots_are_durable(self):
        task = self.create()
        allowed = self.upload(task, filename='explicit.pdf')
        self.upload(task, filename='not-in-document.pdf')
        unrelated_task = self.create()
        self.upload(unrelated_task, filename='other-task.pdf')
        task = self.save_doc(task, file_document(allowed['id']))
        self.execute(task)
        self.restart()
        self.office.tick()
        submission = next(call for call in self.native.calls if call[1] == 'POST' and call[2] is None)
        self.assertIn('explicit.pdf', submission[4]['input'])
        self.assertNotIn('not-in-document.pdf', submission[4]['input'])
        self.assertNotIn('other-task.pdf', submission[4]['input'])
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        inbox, _outbox = self.office.media.run_directories(run['id'])
        self.assertEqual([path.name for path in inbox.iterdir()], [allowed['id'] + '.pdf'])
        self.native.complete('Resultado para revisar.')
        self.office.tick()
        task = self.item(task['id'])
        self.request('comment_create', work_id=task['id'], body=self.comment_body(task))
        self.office.tick()
        submissions = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(len(submissions), 2)
        self.assertIn('explicit.pdf', submissions[-1][4]['input'])
        self.assertNotIn('not-in-document.pdf', submissions[-1][4]['input'])
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_execution_files').fetchone()[0], 2)

    def test_upload_quotas_and_chat_expiration_do_not_delete_task_files(self):
        task = self.create()
        file = self.upload(task)
        self.office.db.execute('UPDATE office_media SET created=1 WHERE id=?', (file['id'],))
        self.office.media._expire()
        self.assertEqual(len(self.request('files_list', work_id=task['id'])['files']), 1)
        self.office.db.execute('UPDATE office_media SET size=? WHERE id=?', (MAX_FILE_SIZE * 5, file['id']))
        self.assert_error('media_quota', self.begin, task)

    def test_expired_abandoned_uploads_release_pending_quota_without_deleting_documents(self):
        task = self.create()
        finalized = self.upload(task)
        task = self.save_doc(task, file_document(finalized['id']))
        self.office.db.execute('UPDATE office_media SET created=1 WHERE id=?', (finalized['id'],))
        abandoned = []
        for _ in range(10):
            _, file = self.begin(task)
            abandoned.append(file['id'])
            self.request('file_chunk', work_id=task['id'], file_id=file['id'], body={'offset': 0, 'data_base64': 'JVBERi0='})
        self.assert_error('media_quota', self.begin, task)
        self.office.db.execute("UPDATE office_media SET created=1 WHERE status='uploading' AND storage_scope='work'")
        _, fresh = self.begin(task)
        self.assertEqual(fresh['status'], 'uploading')
        for file_id in abandoned:
            self.assertIsNone(self.office.db.execute('SELECT 1 FROM office_media WHERE id=?', (file_id,)).fetchone())
            self.assertIsNone(self.office.db.execute('SELECT 1 FROM office_work_files WHERE media_id=?', (file_id,)).fetchone())
            self.assertIsNone(self.office.db.execute('SELECT 1 FROM office_media_chunks WHERE media=?', (file_id,)).fetchone())
        self.assertEqual(self.item(task['id'])['document'], file_document(finalized['id']))
        self.assertEqual([file['id'] for file in self.request('files_list', work_id=task['id'])['files']], [finalized['id']])
        self.assertTrue(self.request('file_download', work_id=task['id'], attachment_id=finalized['id'])['data_base64'])
        self.request('file_discard', work_id=task['id'], file_id=fresh['id'], body={})
        self.office.db.execute('UPDATE office_media SET created=1 WHERE id=?', (fresh['id'],))
        self.begin(task)
        self.assertIsNone(self.office.db.execute('SELECT 1 FROM office_media WHERE id=?', (fresh['id'],)).fetchone())

    def test_finalize_audit_failure_rolls_back_and_gets_do_not_write(self):
        task = self.create()
        data = b'%PDF-fixture'
        _, file = self.begin(task, data)
        self.chunks(task, file['id'], data)
        with patch.object(self.office.work_registry, 'audit', side_effect=RuntimeError('failed audit')):
            with self.assertRaises(RuntimeError):
                self.request('file_complete', work_id=task['id'], file_id=file['id'], body={})
        self.assertEqual(self.request('file_info', work_id=task['id'], file_id=file['id'])['file']['status'], 'uploading')
        self.request('file_complete', work_id=task['id'], file_id=file['id'], body={})
        before = self.office.db.total_changes
        self.request('files_list', work_id=task['id'])
        self.request('file_info', work_id=task['id'], file_id=file['id'])
        self.request('file_download', work_id=task['id'], attachment_id=file['id'])
        self.assertEqual(self.office.db.total_changes, before)


class WorkFilesApiTests(unittest.TestCase):
    tearDown = api_fixtures.WorkApiTests.tearDown
    headers = api_fixtures.WorkApiTests.headers
    upstream = api_fixtures.WorkApiTests.upstream
    path = api_fixtures.WorkApiTests.path

    def setUp(self):
        api_fixtures.WorkApiTests.setUp(self)
        outer = self
        class Bridge:
            def request(self, *args, **kwargs):
                outer.action_calls.append((args, kwargs))
                if args[0] == 'office_work_file_download':
                    return {'attachment': {'size': 9, 'name': 'file.pdf', 'mime_type': 'application/pdf'},
                            'offset': 0, 'eof': True, 'data_base64': base64.b64encode(b'%PDF-test').decode()}
                return {'files': [], 'capabilities': {'upload_files': True}}
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           office_operations=Bridge()), base_url='http://127.0.0.1:4187')

    def test_viewer_reads_owner_operator_upload_and_exact_ids_are_forwarded(self):
        work_id, file_id = str(uuid4()), str(uuid4())
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        for role in ('viewer', 'operator', 'owner'):
            with patch.object(self.gateway, 'memberships', return_value=[{'organization_id': ORG_A, 'role': role}]):
                read = self.client.get(self.path('/' + work_id + '/files'), headers=self.headers())
                self.assertEqual(read.status_code, 200)
                self.assertEqual(read.json()['capabilities']['upload_files'], role != 'viewer')
                for suffix, operation, body in [('/files', 'office_work_files_begin', {'idempotency_key': str(uuid4())}),
                    ('/files/' + file_id + '/chunks', 'office_work_file_chunk', {'offset': 0, 'data_base64': 'YQ=='}),
                    ('/files/' + file_id + '/complete', 'office_work_file_complete', {}),
                    ('/files/' + file_id + '/discard', 'office_work_file_discard', {})]:
                    self.action_calls.clear()
                    response = self.client.post(self.path('/' + work_id + suffix), headers=headers, json=body)
                    self.assertEqual(response.status_code, 403 if role == 'viewer' else 200)
                    if role == 'viewer':
                        self.assertEqual(self.action_calls, [])
                    else:
                        self.assertEqual(self.action_calls[-1][0][0], operation)
                        self.assertEqual(self.action_calls[-1][1]['work_id'], work_id)
                        self.assertEqual(self.action_calls[-1][1]['actor_id'], USER_A)
                        self.assertEqual(self.action_calls[-1][1]['body'], body)

    def test_stream_requires_auth_and_scopes_task_before_returning_pdf(self):
        work_id, file_id = str(uuid4()), str(uuid4())
        path = self.path('/' + work_id + '/files/' + file_id + '/content') + '&inline=true'
        response = self.client.get(path, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'%PDF-test')
        self.assertTrue(response.headers['content-disposition'].startswith('inline;'))
        self.assertEqual(self.action_calls[-1][1]['work_id'], work_id)
        self.assertEqual(self.action_calls[-1][1]['attachment_id'], file_id)
        self.action_calls.clear()
        self.assertEqual(self.client.get(path, headers=self.headers('token-b')).status_code, 404)
        self.assertEqual(self.client.get(path, headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.action_calls, [])
