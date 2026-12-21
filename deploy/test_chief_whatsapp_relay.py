import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from uuid import uuid4

from deploy.chief_whatsapp import doers_chief_whatsapp as shared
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


class FakeStream:
    def __init__(self, pid, uid):
        self.pid, self.uid = pid, uid

    def getsockopt(self, *_args):
        import struct
        return struct.pack("3i", self.pid, self.uid, 987)


@unittest.skipUnless(hasattr(socket, "SO_PEERCRED"), "SO_PEERCRED is Linux-only")
class ContainerGatewayPeerTest(unittest.TestCase):
    UID = 22003
    SCOPE = "0::/system.slice/docker-" + "a" * 64 + ".scope"
    SUPERVISE = b"/opt/tools/python/bin/python3\0-S\0/opt/platform/deploy/tenants/supervise.py\0"
    GATEWAY = b"/opt/tools/python/bin/python3\0-m\0hermes_cli.main\0gateway\0run\0--external-supervisor\0"

    def setUp(self):
        self.proc = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.proc))
        self.process(490, ppid=1, uid=self.UID, nspid="490 1", start=95, cmd=b"/sbin/docker-init\0--\0python3\0")
        self.process(500, ppid=490, uid=self.UID, nspid="500 7", start=100, cmd=self.SUPERVISE)
        self.process(510, ppid=500, uid=self.UID, nspid="510 12", start=110, cmd=self.GATEWAY)
        self.process(520, ppid=510, uid=self.UID, nspid="520 20", start=200, cmd=b"bash\0-c\0ls\0")

    def process(self, pid, *, ppid, uid, nspid, start, cmd, cgroup=None):
        folder = self.proc / str(pid)
        folder.mkdir()
        (folder / "status").write_text(f"Name:\tx\nPPid:\t{ppid}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\nNSpid:\t{nspid}\n")
        fields = ["S"] + ["0"] * 18 + [str(start)] + ["0"] * 10
        (folder / "stat").write_text(f"{pid} (x) " + " ".join(fields))
        (folder / "cgroup").write_text((cgroup or self.SCOPE) + "\n")
        (folder / "cmdline").write_bytes(cmd)

    def peer(self):
        from deploy.chief_whatsapp.relay_service import ContainerGatewayPeer
        return ContainerGatewayPeer(self.UID, proc_root=self.proc)

    def test_accepts_the_gateway_started_by_container_init(self):
        self.assertEqual(self.peer().check_socket(FakeStream(510, self.UID)), (510, self.UID, 110))

    def test_rejects_commands_the_agent_runs(self):
        with self.assertRaises(RelayProtocolError):
            self.peer().check_socket(FakeStream(520, self.UID))

    def test_rejects_a_daemonized_copy_of_the_gateway_command(self):
        # Same argv as a supervisor child, but started after the real gateway.
        self.process(530, ppid=500, uid=self.UID, nspid="530 30", start=300, cmd=self.GATEWAY)
        with self.assertRaises(RelayProtocolError):
            self.peer().check_socket(FakeStream(530, self.UID))
        self.assertEqual(self.peer().check_socket(FakeStream(510, self.UID))[0], 510)

    def test_rejects_another_uid_a_foreign_cgroup_or_a_non_init_parent(self):
        with self.assertRaises(RelayProtocolError):
            self.peer().check_socket(FakeStream(510, 22001))
        self.process(610, ppid=500, uid=self.UID, nspid="610 40", start=90, cmd=self.GATEWAY,
                     cgroup="0::/system.slice/docker-" + "b" * 64 + ".scope")
        self.assertEqual(self.peer().check_socket(FakeStream(510, self.UID))[0], 510)
        with self.assertRaises(RelayProtocolError):
            self.peer().check_socket(FakeStream(610, self.UID))
        # A daemonized copy is re-parented to the container init, not the supervisor.
        self.process(710, ppid=490, uid=self.UID, nspid="710 50", start=60, cmd=self.GATEWAY)
        with self.assertRaises(RelayProtocolError):
            self.peer().check_socket(FakeStream(710, self.UID))
        # A fake supervisor outside a container init is refused.
        self.process(800, ppid=1, uid=self.UID, nspid="800", start=40, cmd=self.SUPERVISE)
        self.process(810, ppid=800, uid=self.UID, nspid="810", start=45, cmd=self.GATEWAY)
        with self.assertRaises(RelayProtocolError):
            self.peer().check_socket(FakeStream(810, self.UID))

    def test_rejects_a_different_start_time_than_the_checked_request(self):
        with self.assertRaises(RelayProtocolError):
            self.peer().check_socket(FakeStream(510, self.UID), expected_starttime=111)

    def test_environment_selects_host_or_container(self):
        from deploy.chief_whatsapp.relay_service import ContainerGatewayPeer, gateway_peer_from_environment
        self.assertIsInstance(gateway_peer_from_environment({}), GatewayPeer)
        peer = gateway_peer_from_environment({"DOERS_CHIEF_GATEWAY": "container", "DOERS_CHIEF_GATEWAY_UID": "22003"})
        self.assertIsInstance(peer, ContainerGatewayPeer)
        with self.assertRaises(ValueError):
            gateway_peer_from_environment({"DOERS_CHIEF_GATEWAY": "container", "DOERS_CHIEF_GATEWAY_UID": "999"})
        with self.assertRaises(ValueError):
            gateway_peer_from_environment({"DOERS_CHIEF_GATEWAY": "other"})


if __name__ == "__main__":
    unittest.main()
