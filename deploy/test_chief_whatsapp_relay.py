import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.chief_whatsapp import doers_chief_whatsapp as shared
from deploy.chief_whatsapp import relay_service
from deploy.chief_whatsapp.relay_service import (
    AGENT_ID,
    ORGANIZATION_ID,
    BindingStore,
    GatewayPeer,
    RelayProtocolError,
    RelayService,
)


PHONE = "15550102030@s.whatsapp.net"
LID = "12345678901@lid"
OWNER_ONE = "12a2f838-7bc8-4410-a877-850c11783f16"
OWNER_TWO = "7c271fa0-427f-46c9-a58f-e6b32b979a44"
MESSAGE = {
    "chat": PHONE,
    "sender": PHONE,
    "profile": "default",
    "session": "native-session-1",
    "message": "message-1",
}


class Peer:
    def __init__(self):
        self.calls = 0

    def check_socket(self, _stream, *, expected_starttime=None):
        self.calls += 1
        if expected_starttime not in (None, 42):
            raise AssertionError('Relay changed the peer starttime')
        return 17, 999, 42


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.binding = Path(self.tmp.name) / "binding.json"
        self._set_binding(OWNER_ONE)
        self.sent = []

        def request(path, payload, timeout):
            self.sent.append((str(path), payload, timeout))
            return {"events": []}

        self.peer = Peer()
        self.relay = RelayService(
            binding=BindingStore(self.binding, require_root_owner=False),
            gateway_peer=self.peer,
            settings_socket=Path(self.tmp.name) / "private.sock",
            request_unix_fn=request,
            require_private_socket=False,
            shared=shared,
        )

    def _set_binding(self, actor, chat=PHONE):
        self.binding.write_text(json.dumps({"actor_id": actor, "chat": chat, "sender": PHONE}))
        os.chmod(self.binding, 0o640)

    def test_tools_and_read_wire_keep_fixed_scope_and_reload_actor(self):
        self.assertEqual(
            self.relay.handle({"operation": shared.TOOLS, "message": MESSAGE}),
            {"data": {"events": []}},
        )
        self.assertEqual(
            self.sent[0][1],
            {
                "operation": shared.TOOLS,
                "organization_id": ORGANIZATION_ID,
                "agent_id": AGENT_ID,
                "profile_id": "default",
                "actor_id": OWNER_ONE,
                "context": shared.CONTEXT,
            },
        )
        self._set_binding(OWNER_TWO)
        self.relay.handle({
            "operation": shared.READ,
            "message": MESSAGE,
            "tool_name": "gmail_search_messages",
            "arguments": {"query": "fixture"},
        })
        self.assertEqual(self.sent[-1][1]["actor_id"], OWNER_TWO)
        self.assertEqual(set(self.sent[-1][1]), {
            "operation", "organization_id", "agent_id", "profile_id", "actor_id", "context",
            "tool_name", "arguments",
        })

    def test_an_action_carries_the_attested_message_and_a_longer_wait(self):
        ask = {"operation": shared.CONNECTED_ACTION, "message": MESSAGE, "action": "confirmar", "arguments": {}, "text": "sim", "shown": ["ABCDEF"]}
        self.relay.handle(ask)
        _, wire, timeout = self.sent[-1]
        self.assertEqual({k: wire[k] for k in ("actor_id", "action", "arguments", "turn")}, dict(
            actor_id=OWNER_ONE, action="confirmar", arguments={},
            turn=dict(conversation="whatsapp", message=MESSAGE["message"], text="sim", shown=["ABCDEF"])))
        self.assertNotIn("text", wire)
        self.assertGreater(timeout, 44)
        for wrong in ({"actor_id": OWNER_TWO}, {"turn": {}}, {"arguments": []}, {"action": 7}, {"text": None}, {"shown": "ABCDEF"},
                      {"message": {**MESSAGE, "sender": "15550102031@s.whatsapp.net"}}):
            with self.assertRaises(RelayProtocolError, msg=wrong):
                self.relay.handle(ask | wrong)
        self.assertEqual(len(self.sent), 1)

    def test_shape_route_and_binding_mismatch_are_denied_before_c(self):
        bad = {
            "operation": shared.TOOLS,
            "message": MESSAGE,
            "tool_name": "not-allowed-on-tools",
            "arguments": {},
        }
        with self.assertRaises(RelayProtocolError):
            self.relay.handle(bad)
        with self.assertRaises(RelayProtocolError):
            self.relay.handle({
                "operation": shared.READ,
                "message": {**MESSAGE, "sender": "15550102031@s.whatsapp.net"},
                "tool_name": "gmail_search_messages",
                "arguments": {},
            })
        self.assertEqual(self.sent, [])

    def test_lid_only_requires_the_exact_provisioned_pair(self):
        self._set_binding(OWNER_ONE, chat=LID)
        for sender in (LID, PHONE):
            self.relay.handle({'operation': shared.TOOLS, 'message': {**MESSAGE, 'chat': LID, 'sender': sender}})
        other_lid = '12345678902@lid'
        for chat, sender in ((other_lid, other_lid), (LID, other_lid), (LID, '15550102031@s.whatsapp.net')):
            with self.assertRaises(RelayProtocolError):
                self.relay.handle({'operation': shared.TOOLS, 'message': {**MESSAGE, 'chat': chat, 'sender': sender}})
        self.assertEqual([payload['actor_id'] for _, payload, _ in self.sent], [OWNER_ONE] * 2)

    def test_connection_checks_gateway_before_and_after_read_and_returns_envelope(self):
        left, right = socket.socketpair()
        try:
            payload = {"operation": shared.TOOLS, "message": MESSAGE}
            left.sendall(json.dumps(payload).encode() + b"\n")
            self.relay.handle_connection(right)
            response = json.loads(left.makefile("rb").readline())
        finally:
            left.close()
            right.close()
        self.assertEqual(response, {"data": {"events": []}})
        self.assertEqual(self.peer.calls, 2)

    def test_broken_connection_does_not_stop_the_listener(self):
        left, right = socket.socketpair()
        with right:
            left.close()
            self.relay.handle_connection(right)

    def test_a_quick_reading_does_not_wait_behind_a_slow_action(self):
        listener, ends = socket.socket(socket.AF_UNIX), threading.Event()
        directory = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(directory.cleanup)
        path = directory.name + '/relay'
        listener.bind(path)
        listener.listen()

        class Relay:
            def handle_connection(self, stream):
                if stream.recv(1) == b's':
                    ends.wait(5)
                stream.sendall(b'x')

        def run():
            with contextlib.suppress(OSError):
                relay_service.serve(socket_path=path, service=Relay())
        with patch.object(relay_service, 'make_listener', return_value=listener):
            threading.Thread(target=run, daemon=True).start()
            with socket.socket(socket.AF_UNIX) as slow, socket.socket(socket.AF_UNIX) as quick:
                slow.connect(path)
                slow.sendall(b's')
                quick.settimeout(2)
                quick.connect(path)
                quick.sendall(b'q')
                self.assertEqual(quick.recv(1), b'x')
                ends.set()
                self.assertEqual(slow.recv(1), b'x')


@unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'Linux kernel peer credentials')
class LinuxPeerTests(unittest.TestCase):
    def test_kernel_distinguishes_gateway_from_child_with_same_uid(self):
        pid, uid = os.getpid(), os.getuid()
        cgroup = Path('/proc/self/cgroup').read_text().splitlines()[0].split(':', 2)[2]
        systemctl = lambda *args, **kwargs: SimpleNamespace(
            stdout=f'MainPID={pid}\nActiveState=active\nControlGroup={cgroup}\n')
        peer = GatewayPeer(uid=uid, systemctl=systemctl)
        name = 'doers-chief-peer-' + uuid4().hex
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind('\x00' + name)
            listener.listen()
            listener.settimeout(3)
            with socket.socket(socket.AF_UNIX) as gateway:
                gateway.connect('\x00' + name)
                with listener.accept()[0] as connection:
                    identified = peer.check_socket(connection)
                    self.assertEqual(identified[:2], (pid, uid))
                    with self.assertRaises(RelayProtocolError):
                        peer.check_socket(connection, expected_starttime=identified[2] + 1)
            code = ('import socket,sys\nwith socket.socket(socket.AF_UNIX) as child:\n'
                    ' child.connect(chr(0)+sys.argv[1]); child.settimeout(3); child.recv(1)\n')
            with subprocess.Popen([sys.executable, '-IBc', code, name]) as child:
                with listener.accept()[0] as connection:
                    with self.assertRaises(RelayProtocolError) as error:
                        peer.check_socket(connection)
                    self.assertEqual(error.exception.status, 403)
                    connection.sendall(b'x')
                self.assertEqual(child.wait(3), 0)


if __name__ == "__main__":
    unittest.main()
