"""Loopback-only tenant UI fixture. No real auth, QR pairing or provider requests.

Run: /private/tmp/doers-tenant-venv/bin/python scripts/serve-tenant-fixture.py
Login: operator@example.test / Fixture-Only-123
The image is a generated checkerboard, not a scannable WhatsApp QR code.
"""
import base64
import importlib.util
import json
import struct
import zlib
from datetime import timedelta
from pathlib import Path

import httpx

spec = importlib.util.spec_from_file_location('ui_fixture', Path(__file__).with_name('serve-ui-fixture.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
from backend.tenant_integrations import utc_now
from backend.operations import BrokerError

fixture.PORT = 4199
fixture.ORGS[0]['name'] = 'Operação A · fictícia'
fixture.ORGS[1]['name'] = 'Operação B · fictícia'
original_upstream = fixture.upstream


def upstream(request):
    if request.url.path == '/rest/v1/organizations' and request.method == 'PATCH':
        uid = fixture.identity(request.headers)
        if uid != fixture.U:
            return httpx.Response(401, json={})
        params = request.url.params
        target = next((item for item in fixture.ORGS if item['id'] == fixture.A and
                       params.get('id') == 'eq.' + item['id'] and
                       params.get('name') == 'eq.' + item['name']), None)
        if target is None:
            return httpx.Response(200, json=[])
        body = json.loads(request.content)
        if set(body) != {'name'}:
            return httpx.Response(400, json={})
        target['name'] = body['name']
        return httpx.Response(200, json=[target.copy()])
    return original_upstream(request)


fixture.upstream = upstream


def mock_image():
    """Checkerboard only, with no encoded data or pairing capability."""
    size = 176
    rows = b''.join(b'\0' + b''.join((b'\x26\x26\x26' if ((x // 11) + (y // 11)) % 2 else b'\xff\xff\xff')
                                     for x in range(size)) for y in range(size))
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    image = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)) +
             chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
    return 'data:image/png;base64,' + base64.b64encode(image).decode()


class FakeIntegrationBroker:
    def __init__(self, organization_id, agent_id):
        self.scope = organization_id, agent_id
        self.states = {}

    def request(self, operation, organization_id, agent_id, **kwargs):
        if (organization_id, agent_id) != self.scope:
            raise BrokerError('not_found', 404)
        profile = kwargs.get('profile_id', 'default')
        state = self.states.setdefault(profile, {'whatsapp': 'disconnected', 'gmail': 'disconnected'})
        if operation == 'whatsapp_connect': state['whatsapp'] = 'qr_pending'
        elif operation == 'whatsapp_disconnect': state['whatsapp'] = 'disconnected'
        elif operation in ('composio_connect', 'composio_disconnect'):
            integration_id = kwargs.get('integration_id')
            if integration_id != 'gmail': raise BrokerError('integration_not_configured', 503)
            state['gmail'] = 'connected' if operation == 'composio_connect' else 'disconnected'
        elif operation != 'integration_status': raise BrokerError('not_found', 404)
        now = utc_now()
        rows = []
        for identifier, value in state.items():
            row = {'id': identifier, 'state': value, 'configured': True, 'observed_at': now.isoformat(),
                   'expires_at': (now + timedelta(seconds=120)).isoformat() if value == 'qr_pending' else None,
                   'qr_data_url': mock_image() if value == 'qr_pending' else None,
                   'can_connect': value == 'disconnected', 'can_disconnect': value != 'disconnected'}
            rows.append(row)
        return {'organization_id': organization_id, 'agent_id': agent_id, 'profile_id': profile, 'integrations': rows}


class FixtureBindings(fixture.HermesBindings):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for entry in kwargs.get('entries', []):
            key = entry['organization_id'], entry['agent_id']
            self._integrations[key] = FakeIntegrationBroker(*key)


fixture.HermesBindings = FixtureBindings

if __name__ == '__main__':
    print('Fixture fictícia em http://127.0.0.1:4199; imagem não pareia dispositivos.', flush=True)
    fixture.main()
