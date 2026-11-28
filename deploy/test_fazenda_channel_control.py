import base64
from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import socket
import stat
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
import zlib

from deploy.fazenda_control import channel


def identifier():
    return str(uuid4())


def policy(**fields):
    return dict({'senders': [], 'groups': [], 'direct_messages': False, 'group_mode': 'mention_or_reply'}, **fields)


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 29 29"><path fill="white" '
       'd="M0 0h29v29H0z"/><path fill="black" d="M4 4h1v1h-1zM24 24h1v1h-1z"/></svg>')


class NativeChannel:
    def __init__(self):
        self.lock = threading.RLock()
        self.process = None
        self.value = {'state': 'not_paired'}
        self.starts = 0
        self.policy_data = policy(finance='identity_link_required')
        self.saves = 0

    def connect(self):
        self.starts += 1
        self.process = Mock()
        self.process.poll.return_value = None
        self.value = {'state': 'starting'}

    def policy(self):
        return self.policy_data

    def set_policy(self, value):
        self.saves += 1
        self.policy_data = dict(value, finance='identity_link_required')


class ChannelControlTests(unittest.TestCase):
    def setUp(self):
        self.native = NativeChannel()
        self.control = channel.Control(self.native, identifier(), identifier())
        self.scope = dict(self.control.scope, actor_id=identifier())

    def request(self, operation, **fields):
        return self.control.request(dict(self.scope, operation=operation, **fields))

    def status(self, **fields):
        [result] = self.request('integration_status', **fields)['integrations']
        return result

    def set_qr(self, **fields):
        self.native.connect()
        self.native.value = dict({'state': 'qr', 'qr_svg': SVG, 'expires_at': int(time.time() * 1000) + 40_000}, **fields)

    def assert_error(self, code, status, operation, **fields):
        with self.assertRaises(channel.RequestError) as error:
            self.request(operation, **fields)
        self.assertEqual((error.exception.code, error.exception.status), (code, status))

    def test_route_scope_and_bad_arguments_do_not_access_native_channel(self):
        fake = Mock()
        self.control.channel = fake
        for field, value in [('organization_id', identifier()), ('agent_id', identifier()), ('profile_id', 'clara')]:
            self.assert_error('not_found', 404, 'integration_status', **{field: value})
        self.assert_error('not_found', 404, 'whatsapp_disconnect', idempotency_key=identifier())
        self.assert_error('not_found', 404, 'list_finance')
        self.assert_error('invalid_change', 400, 'integration_status', actor_id='invalid')
        self.assert_error('invalid_change', 400, 'integration_status', include_qr=1)
        self.assert_error('invalid_change', 400, 'whatsapp_connect', idempotency_key='invalid')
        self.assert_error('invalid_change', 400, 'whatsapp_connect', idempotency_key=identifier(), session='/other')
        self.assert_error('invalid_change', 400, 'fazenda_whatsapp_policy', finance=True)
        self.assertEqual(fake.mock_calls, [])

    def test_new_and_replayed_keys_share_one_start(self):
        keys = [identifier() for _ in range(20)]
        with (patch.object(channel, 'credentials_state', return_value='missing'),
              patch.object(channel, 'bridge_port_in_use', return_value=False)):
            with ThreadPoolExecutor(max_workers=8) as pool:
                states = list(pool.map(lambda key: self.request('whatsapp_connect', idempotency_key=key), keys + keys))
        self.assertTrue(all(value['integrations'][0]['state'] == 'connecting' for value in states))
        self.assertEqual(self.native.starts, 1)
        self.native.process.poll.return_value = 1
        with (patch.object(channel, 'credentials_state', return_value='missing'),
              patch.object(channel, 'bridge_port_in_use', return_value=False)):
            self.request('whatsapp_connect', idempotency_key=keys[0])
            self.assertEqual(self.native.starts, 1)
            self.request('whatsapp_connect', idempotency_key=identifier())
        self.assertEqual(self.native.starts, 2)

    def test_invalid_persisted_credentials_block_connect_instead_of_pairing(self):
        with (patch.object(channel, 'credentials_state', return_value='invalid'),
              patch.object(channel, 'bridge_port_in_use', return_value=False)):
            self.assert_error('integration_unavailable', 503, 'whatsapp_connect', idempotency_key=identifier())
        self.assertEqual(self.native.starts, 0)

    def test_occupied_bridge_port_blocks_start_even_without_wrapper(self):
        with (patch.object(channel, 'bridge_port_in_use', return_value=True),
              patch.object(channel, 'credentials_state') as creds):
            self.assert_error('integration_unavailable', 503, 'whatsapp_connect', idempotency_key=identifier())
            creds.assert_not_called()
        self.assertEqual(self.native.starts, 0)

    def test_qr_only_on_explicit_opt_in_live_process_and_bounded_ttl(self):
        self.set_qr()
        without_image = self.status()
        self.assertEqual(without_image['state'], 'connecting')
        self.assertIsNone(without_image['qr_data_url'])
        self.assertIsNone(without_image['expires_at'])
        item = self.status(include_qr=True)
        self.assertEqual(item['state'], 'qr_pending')
        self.assertTrue(item['qr_data_url'].startswith('data:image/png;base64,'))
        self.assertFalse(item['can_disconnect'])
        self.assertNotIn('connection_mode', item)
        error_path = '<script>SHOULD_NOT_BE_DISCLOSED</script>'
        self.native.value['qr_svg'] = error_path
        self.assertNotIn(error_path, json.dumps(self.status(include_qr=True)))
        self.native.value.update(qr_svg=SVG, expires_at=int(time.time() * 1000) + 60_000)
        self.assertEqual(self.status(include_qr=True)['state'], 'error')
        self.native.value['expires_at'] = int(time.time() * 1000) - 1
        item = self.status(include_qr=True)
        self.assertEqual(item['state'], 'connecting')
        self.assertIsNone(item['qr_data_url'])
        self.native.value['expires_at'] = int(time.time() * 1000) + 40_000
        self.native.process.poll.return_value = 0
        self.assertIsNone(self.status(include_qr=True)['qr_data_url'])

    def test_connected_requires_all_evidence_and_has_no_phone(self):
        self.native.connect()
        self.native.value = {'state': 'connected', 'number': '12345'}
        with patch.object(channel, 'bridge_connected', return_value=True), patch.object(channel, 'credentials_state', return_value='paired'):
            item = self.status()
        self.assertEqual(item['state'], 'connected')
        self.assertFalse(item['can_connect'])
        self.assertFalse(item['can_disconnect'])
        self.assertNotIn('connected_number', item)
        self.assertNotIn('number', item)
        with patch.object(channel, 'bridge_connected', return_value=True), patch.object(channel, 'credentials_state', return_value='unpaired'):
            self.assertEqual(self.status()['state'], 'error')
        with patch.object(channel, 'bridge_connected', return_value=False):
            self.assertEqual(self.status()['state'], 'error')
        self.native.process.poll.return_value = 1
        with patch.object(channel, 'bridge_connected') as health:
            self.assertEqual(self.status()['state'], 'error')
            health.assert_not_called()

    def test_health_is_only_fixed_loopback_and_requires_exact_session(self):
        with patch.object(channel.http.client, 'HTTPConnection') as factory:
            connection = factory.return_value
            response = connection.getresponse.return_value
            response.status = 200
            for data, result in [({'session': '/channel/session', 'status': 'connected'}, True),
                                 ({'session': '/channel/other', 'status': 'connected'}, False),
                                 ({'session': '/channel/session', 'status': 'connected', 'authenticated': False}, False)]:
                response.read.return_value = json.dumps(data).encode()
                self.assertIs(channel.bridge_connected(), result)
            factory.assert_called_with('127.0.0.1', 18871, timeout=0.75)
            connection.request.assert_called_with('GET', '/health')

    def test_credentials_file_rejects_symlink_and_returns_no_identity(self):
        with tempfile.TemporaryDirectory() as location:
            parent = Path(location)
            session = parent / 'session'
            session.mkdir(mode=0o700)
            creds = session / 'creds.json'
            with patch.object(channel, 'SESSION', session):
                self.assertEqual(channel.credentials_state(), 'missing')
                creds.write_text('{"registered":false,"me":{"id":"55555@s.whatsapp.net"},"secret":"omitted"}')
                self.assertEqual(channel.credentials_state(), 'paired')
                creds.write_text('{"registered":false}')
                self.assertEqual(channel.credentials_state(), 'unpaired')
                creds.unlink()
                creds.symlink_to(parent / 'nothing')
                self.assertEqual(channel.credentials_state(), 'invalid')

    def test_valid_revisioned_policy_and_idempotency(self):
        old = self.request('fazenda_whatsapp_policy')
        self.assertEqual(old['policy'], policy())
        self.assertEqual(len(old['revision']), 64)
        value = policy(senders=[{'id': '12345@lid', 'name': 'Operação', 'enabled': True}],
                       groups=[{'id': '123456789@g.us', 'enabled': True}], direct_messages=True)
        key = identifier()
        fields = {'policy': value, 'revision': old['revision'], 'idempotency_key': key}
        saved = self.request('fazenda_whatsapp_policy', **fields)
        self.assertTrue(saved['policy']['direct_messages'])
        self.assertEqual(saved['policy']['senders'], value['senders'])
        self.assertNotIn('finance', saved['policy'])
        self.assertEqual(self.request('fazenda_whatsapp_policy', **fields), saved)
        self.assertEqual(self.native.saves, 1)
        self.assert_error('idempotency_conflict', 409, 'whatsapp_connect', idempotency_key=key)
        self.assert_error('stale_revision', 409, 'fazenda_whatsapp_policy', **dict(fields, idempotency_key=identifier()))
        self.assertEqual(self.native.saves, 1)

    def test_invalid_policy_is_rejected_without_saving(self):
        revision = self.request('fazenda_whatsapp_policy')['revision']
        sender = {'id': '12345@lid', 'enabled': True}
        for invalid in (policy(senders=[sender, sender]), policy(direct_messages=1), policy(finance='enabled'),
                        policy(groups=[dict(sender, extra=True)]), policy(senders=[dict(sender, id='*')])):
            self.assert_error('invalid_change', 400, 'fazenda_whatsapp_policy', policy=invalid,
                              revision=revision, idempotency_key=identifier())
        self.assertEqual(self.native.saves, 0)

    def test_png_preserves_quiet_zone_and_black_modules(self):
        png = base64.b64decode(channel.qr_png(SVG).partition(',')[2], validate=True)
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        width, height = struct.unpack('!II', png[16:24])
        self.assertEqual((width, height), (116, 116))
        size = struct.unpack('!I', png[33:37])[0]
        self.assertEqual(png[37:41], b'IDAT')
        pixels = zlib.decompress(png[41:41 + size])
        self.assertEqual(pixels[16 * (width + 1) + 17], 0)
        self.assertEqual(pixels[16 * (width + 1) + 16], 255)
        self.assertEqual(pixels[1], 255)

    def test_peer_credentials_checked_before_read_and_errors_framed(self):
        stream = Mock()
        with patch.object(socket, 'SO_PEERCRED', 17, create=True):
            stream.getsockopt.return_value = struct.pack('3i', 42, 1000, 10007)
            channel.dispatch(stream, self.control, 999)
            stream.recv.assert_not_called()
            stream.sendall.assert_not_called()
            stream.getsockopt.return_value = struct.pack('3i', 42, 999, 10007)
            stream.recv.return_value = b'{"actor_id":"duplicate","actor_id":"value"}\n'
            channel.dispatch(stream, self.control, 999)
        self.assertEqual(json.loads(stream.sendall.call_args.args[0]), {'error': {'code': 'invalid_change', 'status': 400}})

    def test_frame_rejects_extra_and_oversized_bytes(self):
        stream = Mock()
        stream.recv.return_value = b'{}\n{}\n'
        with self.assertRaises(ValueError):
            channel.frame(stream)
        with patch.object(channel, 'MAX_FRAME', 5):
            stream.recv.return_value = b'xxxxx'
            with self.assertRaises(ValueError):
                channel.frame(stream)

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'Requires Linux Unix peer credentials')
    def test_listener_permissions_and_operation_client_round_trip(self):
        from backend.operations import BrokerError, OperationClient

        with tempfile.TemporaryDirectory() as location:
            directory = Path(location)
            directory.chmod(0o2750)
            path = directory / 'control.sock'
            process = multiprocessing.get_context('fork').Process(
                target=channel.serve, args=(self.native, path),
                kwargs={name: self.scope[name] for name in ('organization_id', 'agent_id')} | {'peer_uid': os.geteuid()},
            )
            process.start()
            try:
                deadline = time.monotonic() + 3
                while True:
                    try:
                        result = OperationClient(path).request('integration_status', **self.scope)
                        break
                    except BrokerError:
                        if not process.is_alive() or time.monotonic() >= deadline:
                            raise
                        time.sleep(0.01)
                info = path.lstat()
                self.assertTrue(stat.S_ISSOCK(info.st_mode))
                self.assertEqual(stat.S_IMODE(info.st_mode), 0o660)
                self.assertEqual((info.st_uid, info.st_gid), (directory.stat().st_uid, directory.stat().st_gid))
                self.assertEqual(result['integrations'][0]['state'], 'disconnected')
            finally:
                process.terminate()
                process.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
