"""Verify the desktop pilot's binding, authorization and read-only contract."""
import base64
from pathlib import Path
import socket
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from uuid import uuid4
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import httpx

from backend.app import create_app
from backend.office_computer import CAPABILITY_OPERATION, FRAME_OPERATION, FRAME_QUALITY, FRAME_SIZE, HermesComputerFrame, MAX_FRAME_BYTES, native_frame
from backend.office_provider_service import OfficeProviderBroker
from backend.operations import BrokerError
from backend.platform import HermesBindings
from backend import test_platform as fixtures
from backend.test_platform import AGENT_A, AGENT_B, ORG_A, ORG_B

FRAME = b'\xff\xd8\xff\xe0fixture\xff\xd9'
FRAME_B64 = base64.b64encode(FRAME).decode()


class OfficeComputerApiTests(unittest.TestCase):
    headers = fixtures.PlatformTests.headers
    tearDown = fixtures.PlatformTests.tearDown

    def upstream(self, request):
        result = fixtures.PlatformTests.upstream(self, request)
        if request.url.path.endswith('/memberships') and request.headers['authorization'] == 'Bearer token-a' and result.json():
            return httpx.Response(200, json=[{'organization_id': ORG_A, 'role': self.role}])
        return result

    def setUp(self):
        self.role = 'owner'
        fixtures.PlatformTests.setUp(self)
        self.pilot = dict(organization_id=ORG_A, agent_id=AGENT_A, allow_provider_changes=True,
                          hermes_home=str(self.homes[ORG_A].resolve()), computer_view_profile='default')
        self.other = dict(organization_id=ORG_B, agent_id=AGENT_B, allow_provider_changes=True,
                          hermes_home=str(self.homes[ORG_B].resolve()))
        self.capture = Mock(return_value={'jpeg_base64': FRAME_B64})
        self.broker = OfficeProviderBroker([self.pilot, self.other], self.root, lambda *_: ['default', 'other'],
                                           native=object(), gateway=self.gateway, computer_frame=self.capture)
        entries = [entry | {'provider_socket': f'/run/fixture-{index}/provider.sock'}
                   for index, entry in enumerate((self.pilot, self.other))]
        self.bindings = HermesBindings(entries=entries)
        def broker_rpc(_client, operation, org, agent, **kwargs):
            return self.broker.request(operation, org, agent, **kwargs)

        rpc = patch('backend.office_provider_service.OperationClient.request', autospec=True, side_effect=broker_rpc)
        rpc.start()
        self.addCleanup(rpc.stop)
        office = Mock()
        office.request.side_effect = lambda *_: {'profiles': [dict(id='default', name='Renamed'),
            dict(id='other', name='Steve', capabilities={'computer_view': True})]}
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings, operations=office),
                                 base_url='http://127.0.0.1:4187')

    def frame(self, profile='default', agent=AGENT_A, org=ORG_A, headers=None, **extra):
        return self.client.get(f'/api/agents/{agent}/office/computer/frame',
                               params={'organization_id': org, **({'profile_id': profile} if profile else {}), **extra},
                               headers=self.headers() if headers is None else headers)

    def test_panel_routes_each_enabled_computer_to_its_own_provider(self):
        first = self.pilot | {'provider_socket': '/run/fixture-a/provider.sock'}
        second = self.other | {'provider_socket': '/run/fixture-b/provider.sock', 'computer_view_profile': 'default'}
        bindings = HermesBindings(entries=[first, second])
        self.assertTrue(bindings.valid)
        for entry in (first, second):
            client = bindings.computer_view_client(entry['organization_id'], entry['agent_id'])
            self.assertEqual(str(client.socket_path), entry['provider_socket'])
        self.assertIsNone(bindings.computer_view_client(ORG_A, AGENT_B))
        self.assertIsNone(bindings.computer_view_client(ORG_B, AGENT_A))

    def test_owner_and_operator_get_successive_fresh_images(self):
        for role in ('owner', 'operator'):
            self.role = role
            data = FRAME.replace(b'fixture', role.encode())
            self.capture.return_value = {'jpeg_base64': base64.b64encode(data).decode()}
            response = self.frame()
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, data)
            self.assertEqual(response.headers['content-type'], 'image/jpeg')
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertEqual(response.headers['cross-origin-resource-policy'], 'same-origin')
        self.assertEqual(self.capture.call_count, 2)
        self.capture.assert_called_with(self.homes[ORG_A].resolve())

    def test_only_owner_or_operator_sees_capability_on_enabled_default(self):
        for role in ('owner', 'operator', 'viewer'):
            self.role = role
            response = self.client.get(f'/api/agents/{AGENT_A}/office', params={'organization_id': ORG_A}, headers=self.headers())
            self.assertEqual(response.status_code, 200)
            profiles = response.json()['profiles']
            self.assertEqual(bool(profiles[0].get('capabilities', {}).get('computer_view')), role != 'viewer')
            self.assertEqual(bool(profiles[0].get('capabilities', {}).get('computer_control')), role != 'viewer')
            self.assertEqual(bool(profiles[0].get('capabilities', {}).get('computer_input_batch')), role != 'viewer')
            self.assertIsNone(profiles[1].get('capabilities', {}).get('computer_view'))
            self.assertIsNone(profiles[1].get('capabilities', {}).get('computer_control'))
        self.capture.assert_not_called()

    def test_disagreeing_panel_and_broker_config_do_not_advertise_the_capability(self):
        self.broker.computer_binding = None
        response = self.client.get(f'/api/agents/{AGENT_A}/office', params={'organization_id': ORG_A}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()['profiles'][0].get('capabilities', {}).get('computer_view'))
        self.assertEqual(self.frame().status_code, 404)
        self.capture.assert_not_called()

    def test_denials_stop_before_capture_and_no_source_selector_is_accepted(self):
        for params, status in [({'headers': {}}, 403), ({'headers': {'X-Doers-Client': 'panel'}}, 401),
                               ({'headers': self.headers('expired')}, 401), ({'profile': 'other'}, 404),
                               ({'profile': None}, 404), ({'agent': AGENT_B}, 404), ({'org': ORG_B}, 404),
                               ({'headers': self.headers('token-b')}, 404), ({'source': '/secret'}, 400),
                               ({'headers': self.headers() | {'Origin': 'https://other.example'}}, 403)]:
            with self.subTest(params=params):
                response = self.frame(**params)
                self.assertEqual(response.status_code, status, response.text)
                self.assertNotIn('/secret', response.text)
        self.role = 'viewer'
        self.assertEqual(self.frame().status_code, 403)
        self.role, self.revoked = 'owner', True
        self.assertEqual(self.frame().status_code, 404)
        response = self.client.post(f'/api/agents/{AGENT_A}/office/computer/frame', json={},
                                    headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'})
        self.assertEqual(response.status_code, 405)
        self.capture.assert_not_called()

    def test_source_errors_and_invalid_images_do_not_return_previous_frames(self):
        self.assertEqual(self.frame().content, FRAME)
        for payload in ('invalid!', base64.b64encode(b'<svg/>').decode(), 'A' * (MAX_FRAME_BYTES * 2)):
            self.capture.return_value = {'jpeg_base64': payload}
            response = self.frame()
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertNotIn('fixture', response.text)
        self.capture.side_effect = BrokerError('computer_unavailable')
        self.assertEqual(self.frame().json()['detail']['code'], 'computer_unavailable')

    def test_control_revalidates_the_binding_role_and_session_on_every_event(self):
        native = Mock()
        native.take.return_value = (7, (100, 640, 480))
        self.broker.computer_control.desktop_factory = lambda _: native
        self.addCleanup(self.broker.computer_control.close)
        origin = {'Origin': 'http://127.0.0.1:4187'}
        def post(action, body, profile='default', headers=None, org=ORG_A, agent=AGENT_A):
            return self.client.post(f'/api/agents/{agent}/office/computer/{action}',
                                    params={'organization_id': org, 'profile_id': profile},
                                    headers=self.headers() | origin if headers is None else headers,
                                    json=body)
        acquire = {'request_id': str(uuid4())}
        for options, expected in [({'profile': 'other'}, 404), ({'org': ORG_B, 'agent': AGENT_B}, 404),
                                  ({'headers': self.headers()}, 400),
                                  ({'headers': self.headers('expired') | origin}, 401)]:
            self.assertEqual(post('acquire', acquire, **options).status_code, expected)
        self.role = 'viewer'
        self.assertEqual(post('acquire', acquire).status_code, 403)
        native.take.assert_not_called()
        self.role = 'operator'
        response = post('acquire', acquire)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(set(response.json()), {'control_id', 'expires_in'})
        self.assertEqual(response.headers['cache-control'], 'no-store')
        handle = {'control_id': response.json()['control_id']}
        key = handle | {'seq': 1, 'event': {'type': 'key', 'key': 'a', 'modifiers': []}}
        self.assertEqual(post('heartbeat', handle).status_code, 200)
        self.role = 'viewer'
        self.assertEqual(post('input', key).status_code, 403)
        self.role = 'owner'
        self.assertEqual(post('input', key | {'event': {'type': 'shell', 'command': 'foo'}}).status_code, 400)
        self.assertEqual(native.use.call_count, 1)
        self.assertEqual(post('input', key).json(), {'ok': True})
        self.assertEqual(post('input', key).status_code, 409)
        self.assertEqual(post('release', handle).json(), {'ok': True})
        self.assertEqual(post('input', key | {'seq': 2}).status_code, 409)
        self.assertEqual(post('acquire', acquire).status_code, 409)
        self.assertEqual(native.use.call_count, 2)

    def test_private_verb_also_requires_exact_binding_and_explicit_profile(self):
        self.assertEqual(self.broker.request(CAPABILITY_OPERATION, ORG_A, AGENT_A, profile_id='default'),
                         {'enabled': True, 'control': True, 'input_batch': True})
        for entry, profile, token, issues, status in [
                (self.other, 'default', 'token-b', {}, 404), (self.pilot, 'other', 'token-a', {}, 404),
                (self.pilot, None, 'token-a', {}, 404), (self.pilot, 'default', None, {}, 401),
                (self.pilot, 'default', 'token-a', {'source': '/secret'}, 400)]:
            with self.assertRaises(BrokerError) as error:
                self.broker.request(FRAME_OPERATION, entry['organization_id'], entry['agent_id'],
                                    profile_id=profile, requester_token=token, **issues)
            self.assertEqual(error.exception.status, status)
        self.capture.assert_not_called()


class NativeComputerFrameTests(unittest.TestCase):
    def test_worker_is_bounded_and_does_not_inherit_screen_selectors(self):
        frame = HermesComputerFrame()
        home = Path('/private/fixture/hermes')
        env = {'HERMES_HOME': str(home), 'DISPLAY': ':99', 'XAUTHORITY': '/wrong', 'OPENAI_API_KEY': 'private'}
        with patch.object(sys, 'platform', 'linux'), patch.dict('os.environ', env, clear=True), \
                patch('backend.office_computer.subprocess.Popen') as launch, \
                patch('backend.office_computer.socket.socketpair', return_value=(Mock(), Mock(__enter__=Mock(), __exit__=Mock()))) as sockets, \
                patch('backend.office_computer.receive', side_effect=TimeoutError) as receive:
            with self.assertRaises(BrokerError):
                frame(home)
            receive.assert_called_once()
            sockets.return_value[0].settimeout.assert_called_once_with(4)
            launch.return_value.kill.assert_called_once()
            self.assertEqual(launch.call_args.kwargs['env']['HERMES_HOME'], str(home))
            self.assertNotIn('DISPLAY', launch.call_args.kwargs['env'])
            self.assertNotIn('XAUTHORITY', launch.call_args.kwargs['env'])
            self.assertNotIn('OPENAI_API_KEY', launch.call_args.kwargs['env'])
            with self.assertRaises(BrokerError):
                frame(home / 'profiles' / 'other')
            launch.assert_called_once()

    def test_native_grab_checks_local_display_scope_and_never_touches_lease(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            home = Path(tmp).resolve()
            state = home / 'bot-desktop'
            state.mkdir()
            lease = state / 'lease.json'
            for filename in ('launcher.pid', 'env', 'Xauthority', lease.name):
                (state / filename).write_text('fixture')
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as rfb:
                rfb.bind(str(state / 'rfb.sock'))
                launcher, display = 150, {'DISPLAY': ':21', 'XAUTHORITY': str(state / 'Xauthority')}
                marker = state / 'sandbox-fixture'
                jpeg = Mock(return_value='data:image/jpeg;base64,' + FRAME_B64)
                mods = {'hermes_constants': SimpleNamespace(get_hermes_home=lambda: home),
                        'tools.bot_desktop': SimpleNamespace(runtime=SimpleNamespace(state_dir=lambda: state,
                             _launcher_pid=lambda: launcher, published_env=lambda: display),
                             sandbox_host=SimpleNamespace(_marker=lambda: marker)),
                        'tools.bot_desktop.thumbnail': SimpleNamespace(thumbnail_data_url=jpeg)}
                with patch.dict(sys.modules, mods), patch.object(socket, 'SO_PEERCRED', 17, create=True), \
                        patch('backend.office_computer.os.getpgid', return_value=launcher) as group, \
                        patch('backend.office_computer.socket.socket') as connection:
                    conn = connection.return_value.__enter__.return_value
                    conn.getsockopt.return_value = struct.pack('3i', 151, home.stat().st_uid, 0)
                    self.assertEqual(native_frame(home), FRAME_B64)
                    conn.connect.assert_called_once_with('\x00/tmp/.X11-unix/X21')
                    self.assertEqual(lease.read_text(), 'fixture')
                    group.return_value = 152
                    with self.assertRaises(BrokerError):
                        native_frame(home)
                    display['DISPLAY'] = 'remote.example:21'
                    with self.assertRaises(BrokerError):
                        native_frame(home)
                    marker.touch()
                    with self.assertRaises(BrokerError):
                        native_frame(home)
                    jpeg.assert_called_once_with(max_size=FRAME_SIZE, quality=FRAME_QUALITY)

                    marker.unlink()
                    display['DISPLAY'] = ':21'
                    group.return_value = launcher
                    runtime = mods['tools.bot_desktop'].runtime
                    runtime._launcher_pid = Mock(return_value=None)
                    runtime.start = Mock(side_effect=lambda **_: setattr(runtime._launcher_pid, 'return_value', launcher))
                    runtime.touch_activity = Mock()
                    with patch.dict('os.environ', {'DOERS_DESKTOP_ON_DEMAND': '1'}):
                        with self.assertRaises(BrokerError):
                            native_frame(state)
                        runtime.start.assert_not_called()
                        self.assertEqual(native_frame(home), FRAME_B64)
                        runtime.start.assert_called_once_with(wait_seconds=6)
                        runtime.touch_activity.assert_called_once()
                    self.assertEqual(lease.read_text(), 'fixture')
