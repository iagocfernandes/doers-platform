"""Browser upload/download transport keeps auth, ownership and bounded IPC intact."""
import base64
import hashlib
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.app import create_app, MAX_OFFICE_UPLOAD, MEDIA_CHUNK_SIZE
from backend import test_platform as fixtures
from backend.test_platform import ORG_A, AGENT_A, USER_A
from backend.operations import BrokerError


class OfficeMediaApiTests(unittest.TestCase):
    headers = fixtures.PlatformTests.headers
    upstream = fixtures.PlatformTests.upstream
    tearDown = fixtures.PlatformTests.tearDown

    def setUp(self):
        fixtures.PlatformTests.setUp(self)
        self.media_calls = []
        self.identifier = str(uuid4())
        self.content = b'private file bytes\n' * 2000
        self.received = bytearray()
        self.meta = {'id': self.identifier, 'name': 'relatório.txt', 'mime_type': 'text/plain',
                     'size': len(self.content), 'status': 'ready'}
        self.corrupt = False
        outer = self

        class MediaBridge:
            def request(self, name, org, agent, actor_id=None, **kwargs):
                outer.media_calls.append((name, org, agent, actor_id, kwargs))
                if kwargs.get('attachment_id', outer.identifier) != outer.identifier:
                    raise BrokerError('not_found', 404)
                if name in ('office_media_begin', 'office_media_info'):
                    return {'attachment': outer.meta, 'chunk_size': MEDIA_CHUNK_SIZE}
                if name == 'office_media_chunk':
                    body = kwargs['body']
                    if body['offset'] != len(outer.received):
                        raise BrokerError('invalid_change', 400)
                    outer.received.extend(base64.b64decode(body['data_base64'], validate=True))
                    return {'attachment': outer.meta}
                if name == 'office_media_complete':
                    return {'attachment': outer.meta}
                if name in ('office_media_download', 'office_work_attachment_download'):
                    offset = kwargs['offset']
                    block = outer.content[offset:offset + MEDIA_CHUNK_SIZE]
                    return {'attachment': outer.meta, 'offset': offset, 'eof': offset + len(block) == len(outer.content),
                            'data_base64': 'corrupt!' if outer.corrupt else base64.b64encode(block).decode()}
                raise AssertionError(name)

        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           office_operations=MediaBridge()), base_url='http://127.0.0.1:4187')
        self.base = f'/api/agents/{AGENT_A}/office/attachments'
        self.query = '?organization_id=' + ORG_A
        self.write_headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}

    def test_stream_upload_forwards_original_bytes_in_small_private_chunks(self):
        body = {'filename': 'relatório.txt', 'mime_type': 'text/plain', 'size_bytes': len(self.content),
                'sha256': hashlib.sha256(self.content).hexdigest(), 'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'require_operator') as allowed:
            begin = self.client.post(self.base + self.query, json=body, headers=self.write_headers)
            self.assertEqual(begin.status_code, 200)
            response = self.client.post(self.base + '/' + self.identifier + '/content' + self.query,
                                       content=self.content, headers=self.write_headers | {'Content-Type': 'application/octet-stream'})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(allowed.call_count, 3)  # begin, upload admission, finalization
        self.assertEqual(bytes(self.received), self.content)
        self.assertEqual(self.media_calls[-1][0], 'office_media_complete')
        for name, org, agent, actor, kwargs in self.media_calls:
            self.assertEqual((org, agent, actor), (ORG_A, AGENT_A, USER_A))
            if name == 'office_media_chunk':
                self.assertLessEqual(len(base64.b64decode(kwargs['body']['data_base64'])), MEDIA_CHUNK_SIZE)

    def test_download_is_private_binary_and_has_safe_utf8_filename(self):
        response = self.client.get(self.base + '/' + self.identifier + '/content' + self.query, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.content)
        self.assertEqual(response.headers['content-length'], str(len(self.content)))
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.headers['x-content-type-options'], 'nosniff')
        self.assertIn("filename*=UTF-8''relat%C3%B3rio.txt", response.headers['content-disposition'])
        self.assertEqual(response.headers['content-security-policy'], "default-src 'none'; sandbox")

    def test_missing_session_foreign_tenant_and_viewer_upload_stop_before_bridge(self):
        path = self.base + '/' + self.identifier + '/content' + self.query
        self.assertEqual(self.client.get(path, headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.client.get(path, headers=self.headers('token-b')).status_code, 404)
        response = self.client.post(path, content=self.content,
                                    headers=self.write_headers | {'Content-Type': 'application/octet-stream'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.media_calls, [])

    def test_cross_origin_wrong_media_type_and_oversize_never_write(self):
        path = self.base + '/' + self.identifier + '/content' + self.query
        raw = self.write_headers | {'Content-Type': 'application/octet-stream'}
        self.assertEqual(self.client.post(path, content=self.content, headers=raw | {'Origin': 'https://foreign.test'}).status_code, 403)
        self.assertEqual(self.client.post(path, content=self.content, headers=self.write_headers).status_code, 400)
        self.assertEqual(self.client.post(path, content=b'x', headers=raw | {'Content-Length': str(MAX_OFFICE_UPLOAD + 1)}).status_code, 400)
        self.assertEqual(self.media_calls, [])

    def test_mismatched_length_never_completes_or_admits_native_work(self):
        with patch.object(self.gateway, 'require_operator'):
            response = self.client.post(self.base + '/' + self.identifier + '/content' + self.query,
                                       content=b'short', headers=self.write_headers | {'Content-Type': 'application/octet-stream'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual([c[0] for c in self.media_calls], ['office_media_info'])

    def test_invalid_download_and_foreign_attachment_return_no_bytes(self):
        path = self.base + '/' + str(uuid4()) + '/content' + self.query
        self.assertEqual(self.client.get(path, headers=self.headers()).status_code, 404)
        self.corrupt = True
        response = self.client.get(self.base + '/' + self.identifier + '/content' + self.query, headers=self.headers())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private file', response.text)

    def test_task_download_scopes_every_chunk_and_only_previews_safe_types(self):
        work_id = str(uuid4())
        path = f'/api/agents/{AGENT_A}/work/{work_id}/attachments/{self.identifier}/content' + self.query + '&inline=true'
        response = self.client.get(path, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.content)
        self.assertTrue(response.headers['content-disposition'].startswith('attachment;'))
        self.assertTrue(all(call[0] == 'office_work_attachment_download' and call[4]['work_id'] == work_id for call in self.media_calls))
        self.meta['mime_type'] = 'image/png'
        self.assertTrue(self.client.get(path, headers=self.headers()).headers['content-disposition'].startswith('inline;'))
        self.meta['size'] = MAX_OFFICE_UPLOAD + 1
        self.assertEqual(self.client.get(path, headers=self.headers()).status_code, 503)
        self.media_calls.clear()
        self.assertEqual(self.client.get(path, headers=self.headers('token-b')).status_code, 404)
        self.assertEqual(self.client.get(path, headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.media_calls, [])
