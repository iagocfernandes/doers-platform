"""Synthetic private attachment storage and real HTTP/ACL integration."""
import base64
import hashlib
import json
import unittest
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.office_actions import OfficeActions
from backend.office_media import CHUNK_SIZE, MAX_FILE_SIZE
from backend import test_office_work as work_fixtures, test_platform as platform_fixtures
from backend.test_office_work import NoRuntime
from backend.test_platform import ORG_A, AGENT_A, USER_A, USER_B


SAMPLES = [('sample.pdf', 'application/pdf', b'%PDF-1.7\nSynthetic attachment\n%%EOF'),
           ('sample.png', 'image/png', base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=')),
           ('sample.jpg', 'image/jpeg', b'\xff\xd8\xff\xe0Synthetic signature fixture\xff\xd9'),
           ('sample.json', 'application/json', b'{"synthetic":true}')]


def upload_body(name, mime, data):
    return {'filename': name, 'mime_type': mime, 'size_bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest(), 'idempotency_key': str(uuid4())}


def file_document(file_id):
    return {'type': 'doc', 'content': [{'type': 'fileAttachment', 'attrs': {'attachmentId': file_id}}]}


class WorkspaceFilesTests(unittest.TestCase):
    setUp = work_fixtures.OfficeWorkTests.setUp
    tearDown = work_fixtures.OfficeWorkTests.tearDown
    error = work_fixtures.OfficeWorkTests.error

    def call(self, action, page_id, actor=None, **kwargs):
        return self.office.request('office_workspace_' + action, self.org, self.agent,
                                   actor_id=actor or self.actor, page_id=page_id, **kwargs)

    def page(self, *, record=False, readers=None, editors=None):
        access = {} if readers is None else {'access': {'readers': readers, 'editors': editors or [self.actor]}}
        if record:
            db = self.office.request('office_work_workspace_databases_create', self.org, self.agent, actor_id=self.actor,
                                     body={'name': 'Synthetic base', 'idempotency_key': str(uuid4()), **access})['item']
            return self.office.request('office_work_workspace_databases_record_create', self.org, self.agent, actor_id=self.actor,
                                       database_id=db['id'], body={'title': 'Synthetic record', 'idempotency_key': str(uuid4())})['item']
        return self.office.request('office_work_workspace_pages_create', self.org, self.agent, actor_id=self.actor,
                                   body={'title': 'Synthetic page', 'idempotency_key': str(uuid4()), **access})['item']

    def upload(self, page, sample=SAMPLES[0]):
        name, mime, data = sample
        body = upload_body(name, mime, data)
        file = self.call('files_begin', page['id'], body=body)['file']
        self.chunks(page['id'], file['id'], data)
        return self.call('file_complete', page['id'], file_id=file['id'], body={})['file']

    def chunks(self, page_id, file_id, data, start=0):
        for offset in range(start, len(data), CHUNK_SIZE):
            self.call('file_chunk', page_id, file_id=file_id,
                      body={'offset': offset, 'data_base64': base64.b64encode(data[offset:offset + CHUNK_SIZE]).decode()})

    def save_document(self, page, value):
        return self.office.request('office_work_workspace_pages_update', self.org, self.agent, actor_id=self.actor,
                                   page_id=page['id'], body={'document': value, 'expected_revision': page['revision'],
                                                           'idempotency_key': str(uuid4())})['item']

    def test_all_inventory_types_attach_to_pages_and_records_and_remain_outside_chat(self):
        for record in (False, True):
            page = self.page(record=record)
            for sample in SAMPLES:
                with self.subTest(record=record, mime=sample[1]):
                    file = self.upload(page, sample)
                    self.assertEqual(file['mime_type'], sample[1])
                    self.assertEqual(file['status'], 'attached')
                    data = self.call('file_download', page['id'], actor=self.other_actor, attachment_id=file['id'])
                    self.assertEqual(base64.b64decode(data['data_base64']), sample[2])
                    page = self.save_document(page, file_document(file['id']))
                    self.error('not_found', self.office.request, 'office_media_info', self.org, self.agent,
                               actor_id=self.actor, attachment_id=file['id'])
            self.assertEqual(self.call('files_list', page['id'])['total'], 4)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_execution_files').fetchone()[0], 0)

    def test_restricted_item_hides_metadata_bytes_and_uploads_from_other_actor(self):
        for record in (False, True):
            page = self.page(record=record, readers=[self.actor])
            file = self.upload(page)
            for action, args in [('files_list', {}), ('file_info', {'file_id': file['id']}),
                                 ('file_download', {'attachment_id': file['id']}),
                                 ('files_begin', {'body': upload_body(*SAMPLES[0])}),
                                 ('file_complete', {'file_id': file['id'], 'body': {}})]:
                self.error('not_found', self.call, action, page['id'], actor=self.other_actor, **args)
            other = self.page()
            self.error('not_found', self.call, 'file_download', other['id'], attachment_id=file['id'])
            self.error('not_found', self.save_document, other, file_document(file['id']))

    def test_reader_can_download_but_cannot_upload_and_pending_is_uploader_only(self):
        page = self.page(readers=[self.actor, self.other_actor])
        body = upload_body(*SAMPLES[0])
        pending = self.call('files_begin', page['id'], body=body)['file']
        self.error('not_found', self.call, 'file_info', page['id'], actor=self.other_actor, file_id=pending['id'])
        self.error('media_incomplete', self.save_document, page, file_document(pending['id']))
        self.error('workspace_access_read_only', self.call, 'files_begin', page['id'], actor=self.other_actor, body=body)
        file = self.upload(page)
        self.assertTrue(self.call('file_download', page['id'], actor=self.other_actor, attachment_id=file['id'])['eof'])
        self.assertFalse(self.call('files_list', page['id'], actor=self.other_actor)['capabilities']['upload_files'])

    def test_largest_inventory_size_resumes_restarts_and_checksums_match(self):
        page = self.page()
        data = b'%PDF-1.7\n' + b'a' * (2488788 - 9)
        self.assertEqual(len(data), 2488788)
        self.assertGreaterEqual(MAX_FILE_SIZE, len(data))
        body = upload_body('large.pdf', 'application/pdf', data)
        pending = self.call('files_begin', page['id'], body=body)['file']
        self.chunks(page['id'], pending['id'], data[:CHUNK_SIZE])
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=NoRuntime())
        replay = self.call('files_begin', page['id'], body=body)['file']
        self.assertEqual(replay['id'], pending['id'])
        self.assertEqual(replay['received_bytes'], CHUNK_SIZE)
        self.chunks(page['id'], pending['id'], data, start=CHUNK_SIZE)
        self.call('file_complete', page['id'], file_id=pending['id'], body={})
        before = self.office.db.total_changes
        self.call('file_complete', page['id'], file_id=pending['id'], body={})
        self.assertEqual(self.office.db.total_changes, before)
        received, offset = bytearray(), 0
        while offset < len(data):
            part = self.call('file_download', page['id'], attachment_id=pending['id'], offset=offset)
            received.extend(base64.b64decode(part['data_base64']))
            offset = part['next_offset']
        self.assertEqual(hashlib.sha256(received).hexdigest(), body['sha256'])

    def test_invalid_content_size_path_and_cross_binding_are_rejected(self):
        page = self.page()
        body = upload_body(*SAMPLES[0])
        self.error('media_size_limit', self.call, 'files_begin', page['id'], body=body | {'size_bytes': MAX_FILE_SIZE + 1})
        self.error('invalid_media', self.call, 'files_begin', page['id'], body=body | {'filename': '../escape.pdf'})
        self.error('unsupported_media_type', self.call, 'files_begin', page['id'], body=body | {'filename': 'page.html', 'mime_type': 'text/html'})
        self.error('not_found', self.office.request, 'office_workspace_files_list', self.other_org, self.agent,
                   actor_id=self.actor, page_id=page['id'])
        for name, mime, data in [('bad.json', 'application/json', b'not-json'), ('bad.png', 'image/png', b'not-png')]:
            pending = self.call('files_begin', page['id'], body=upload_body(name, mime, data))['file']
            self.chunks(page['id'], pending['id'], data)
            self.error('invalid_media_content', self.call, 'file_complete', page['id'], file_id=pending['id'], body={})
        file = self.upload(page)
        self.error('media_already_attached', self.call, 'file_discard', page['id'], file_id=file['id'], body={})

    def test_item_access_is_rechecked_on_later_chunks_and_finalized_reads(self):
        page = self.page(readers=[self.actor, self.other_actor], editors=[self.actor, self.other_actor])
        file = self.upload(page)
        body = upload_body(*SAMPLES[0])
        pending = self.call('files_begin', page['id'], body=body)['file']
        self.assertEqual(self.call('files_begin', page['id'], body=body)['file']['id'], pending['id'])
        self.error('idempotency_conflict', self.call, 'files_begin', page['id'], body=body | {'filename': 'changed.pdf'})
        # Simulate authoritative revocation; no browser-supplied access override exists.
        self.office.db.execute('UPDATE office_workspace_access SET readers=?,editors=? WHERE kind=? AND id=?',
                               (json.dumps([self.other_actor]), json.dumps([self.other_actor]), 'page', page['id']))
        self.error('not_found', self.call, 'file_download', page['id'], attachment_id=file['id'])
        self.error('not_found', self.call, 'file_chunk', page['id'], file_id=pending['id'],
                   body={'offset': 0, 'data_base64': base64.b64encode(SAMPLES[0][2]).decode()})
        self.assertTrue(self.call('file_download', page['id'], actor=self.other_actor, attachment_id=file['id'])['eof'])


class WorkspaceFilesApiTests(unittest.TestCase):
    headers = platform_fixtures.PlatformTests.headers

    def upstream(self, request):
        # Both authenticated synthetic users belong to the same organization.
        if request.headers.get('authorization') in ('Bearer token-a', 'Bearer token-b'):
            if request.url.path == '/rest/v1/memberships':
                return httpx.Response(200, json=[] if self.revoked else [{'organization_id': ORG_A, 'role': self.role}])
            if request.url.path == '/rest/v1/agents':
                return httpx.Response(200, json=[{'id': AGENT_A, 'organization_id': ORG_A, 'name': 'Synthetic', 'role': 'Assistant', 'status': 'active'}])
        return platform_fixtures.PlatformTests.upstream(self, request)

    def setUp(self):
        self.role = 'operator'
        platform_fixtures.PlatformTests.setUp(self)
        self.office = OfficeActions({'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default']}]},
                                    str(self.root / 'workspace.sqlite'), native=NoRuntime())
        self.page = self.office.request('office_work_workspace_pages_create', ORG_A, AGENT_A, actor_id=USER_A,
                                       body={'title': 'Private synthetic page', 'idempotency_key': str(uuid4()),
                                             'access': {'readers': [USER_A], 'editors': [USER_A]}})['item']
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           office_operations=self.office), base_url='http://127.0.0.1:4187')

    def tearDown(self):
        self.office.db.close()
        platform_fixtures.PlatformTests.tearDown(self)

    def path(self, suffix=''):
        return f'/api/agents/{AGENT_A}/work/workspace-pages/{self.page["id"]}/files{suffix}?organization_id={ORG_A}'

    def post(self, suffix, body, token='token-a'):
        return self.client.post(self.path(suffix), headers=self.headers(token) | {'Origin': 'http://127.0.0.1:4187'}, json=body)

    def upload(self, sample=SAMPLES[0]):
        begin = self.post('', upload_body(*sample))
        self.assertEqual(begin.status_code, 200, begin.text)
        file_id = begin.json()['file']['id']
        self.assertEqual(self.post('/' + file_id + '/chunks', {'offset': 0, 'data_base64': base64.b64encode(sample[2]).decode()}).status_code, 200)
        self.assertEqual(self.post('/' + file_id + '/complete', {}).status_code, 200)
        return file_id

    def test_real_route_applies_item_acl_to_two_same_org_actors_and_stream_headers(self):
        for sample in SAMPLES:
            file_id = self.upload(sample)
            path = self.path('/' + file_id + '/content') + '&inline=true'
            good = self.client.get(path, headers=self.headers())
            self.assertEqual(good.status_code, 200)
            self.assertEqual(good.content, sample[2])
            self.assertIn('no-store', good.headers['cache-control'])
            self.assertEqual(good.headers['x-content-type-options'], 'nosniff')
            self.assertIn('sandbox', good.headers['content-security-policy'])
            self.assertTrue(good.headers['content-disposition'].startswith('attachment' if sample[1] == 'application/json' else 'inline'))
            for suffix in ('', '/' + file_id, '/' + file_id + '/content'):
                self.assertEqual(self.client.get(self.path(suffix), headers=self.headers('token-b')).status_code, 404)
                self.assertEqual(self.client.get(self.path(suffix), headers={'X-Doers-Client': 'panel'}).status_code, 401)
            self.assertEqual(self.post('', upload_body(*sample), 'token-b').status_code, 404)

    def test_role_origin_and_membership_are_rechecked_and_no_token_url_grants_access(self):
        file_id = self.upload()
        self.role = 'viewer'
        self.assertEqual(self.post('', upload_body(*SAMPLES[0])).status_code, 403)
        self.assertEqual(self.client.get(self.path('/' + file_id + '/content'), headers=self.headers()).status_code, 200)
        self.role = 'operator'
        self.assertEqual(self.client.post(self.path(), headers=self.headers(), json=upload_body(*SAMPLES[0])).status_code, 400)
        self.assertEqual(self.client.get(self.path('/' + file_id + '/content') + '&token=token-a', headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.revoked = True
        self.assertEqual(self.client.get(self.path('/' + file_id + '/content'), headers=self.headers()).status_code, 404)


if __name__ == '__main__':
    unittest.main()
