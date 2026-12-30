"""Dedicated relay for the original Steve's native WhatsApp integration.

The gateway is deliberately kept dumb: it can submit one admitted native
message at a time, but it cannot select the actor or the C broker.  This
process authenticates the gateway peer, resolves the current host binding,
and sends a narrow request to C's private broker.

The shared validation and transport live in ``doers_chief_whatsapp``.  The
dependency is loaded lazily so this module can be syntax-checked while the
shared contract is being assembled and so tests can inject a fixture.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from contextlib import suppress
from functools import partial
import grp
import socket
import stat
import struct
import subprocess
import threading
from typing import Any, Callable, Mapping
from uuid import UUID


GATEWAY_SERVICE = "steve-gateway.service"
GATEWAY_UID = 999
GATEWAY_GID = 987
SETTINGS_UID = 10002
ORGANIZATION_ID = "f962982e-bb37-4799-9313-237e7f0a62fa"
AGENT_ID = "ba3b1d33-14d9-4b60-b155-5f915c1dc08c"
PROFILE_ID = "default"
RELAY_SOCKET = Path("/run/doers-chief-whatsapp/relay.sock")
SETTINGS_SOCKET = Path(
    "/run/doers-guided-integrations-f962982e/whatsapp-relay.sock"
)
BINDING_FILE = Path("/srv/doers/platform/chief-whatsapp-identity/binding.json")
BINDING_MODE = 0o640
PRIVATE_SOCKET_MODE = 0o660
MAX_FRAME = 384 * 1024
MAX_CONNECTIONS = 8
DEFAULT_TIMEOUT = 12.0
# An action waits for the connected app; the service behind it gives up first.
ACTION_TIMEOUT = 50.0
ACTION_FIELDS = {"action", "arguments", "text", "shown"}


class RelayProtocolError(Exception):
    """An error safe to expose through the small relay envelope."""

    def __init__(self, code: str, status: int = 403):
        self.code = code
        self.status = status
        super().__init__(code)


def _shared_contract():
    """Import the shared contract without copying its security predicates."""
    try:
        from . import doers_chief_whatsapp as contract
    except ImportError:
        try:
            import doers_chief_whatsapp as contract
        except ImportError:
            from deploy.chief_whatsapp import doers_chief_whatsapp as contract
    required = ("CONTEXT", "TOOLS", "READ", "CONNECTED_ACTION", "NativeMessage", "direct_route", "native_route",
                "is_identifier", "request_unix", "RelayError")
    missing = [name for name in required if not hasattr(contract, name)]
    if missing:
        raise RuntimeError("shared Chief WhatsApp contract is incomplete")
    return contract


def _as_error(exc: BaseException, default_code: str = "broker_unavailable",
              default_status: int = 503) -> RelayProtocolError:
    code = getattr(exc, "code", None)
    status = getattr(exc, "status", None)
    if isinstance(code, str) and code and isinstance(status, int) and 400 <= status <= 599:
        return RelayProtocolError(code, status)
    if isinstance(exc, RelayProtocolError):
        return exc
    return RelayProtocolError(default_code, default_status)


def _line_json(stream: socket.socket) -> Mapping[str, Any]:
    """Read exactly one bounded newline-delimited JSON request."""
    data = bytearray()
    while len(data) <= MAX_FRAME:
        chunk = stream.recv(min(4096, MAX_FRAME + 1 - len(data)))
        if not chunk:
            break
        data.extend(chunk)
        if b"\n" in chunk:
            break
    if not data or len(data) > MAX_FRAME or not data.endswith(b"\n") or data.count(b"\n") != 1:
        raise RelayProtocolError("invalid_request", 400)
    try:
        value = json.loads(data[:-1])
    except (TypeError, ValueError, json.JSONDecodeError):
        raise RelayProtocolError("invalid_request", 400) from None
    if not isinstance(value, dict):
        raise RelayProtocolError("invalid_request", 400)
    return value


def _json_line(stream: socket.socket, value: Mapping[str, Any]) -> None:
    stream.sendall(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode() + b"\n")


class GatewayPeer:
    """Check SO_PEERCRED against the current systemd gateway instance."""

    def __init__(self, service: str = GATEWAY_SERVICE, uid: int = GATEWAY_UID,
                 systemctl: Callable[..., subprocess.CompletedProcess] | None = None):
        self.service = service
        self.uid = uid
        self._systemctl = systemctl or subprocess.run

    def _unit(self) -> dict[str, str]:
        try:
            result = self._systemctl(
                ["/usr/bin/systemctl", "show", self.service, "-p", "MainPID", "-p", "ActiveState",
                 "-p", "ControlGroup"],
                check=True, capture_output=True, text=True, timeout=1.0,
            )
        except (OSError, subprocess.SubprocessError, TypeError):
            raise RelayProtocolError("gateway_unavailable", 503) from None
        fields: dict[str, str] = {}
        for line in result.stdout.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                fields[key] = value
        try:
            if fields.get("ActiveState") != "active" or int(fields["MainPID"]) < 2:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise RelayProtocolError("gateway_unavailable", 503) from None
        if not fields.get("ControlGroup"):
            raise RelayProtocolError("gateway_unavailable", 503)
        return fields

    def _proc_snapshot(self, pid: int, expected_cgroup: str) -> int | None:
        try:
            status = Path(f"/proc/{pid}/status").read_text(encoding="ascii")
            uid_line = next(line for line in status.splitlines() if line.startswith("Uid:"))
            proc_uid = int(uid_line.split()[1])
            cgroups = Path(f"/proc/{pid}/cgroup").read_text(encoding="ascii").splitlines()
            proc_stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
            proc_stat = proc_stat[proc_stat.rindex(")") + 1:].split()
            starttime = int(proc_stat[19])
        except (OSError, StopIteration, IndexError, ValueError):
            return None
        expected = expected_cgroup.rstrip("/") or "/"
        actual = []
        for line in cgroups:
            parts = line.split(":", 2)
            if len(parts) == 3:
                actual.append(parts[2].rstrip("/") or "/")
        return starttime if proc_uid == self.uid and expected in actual else None

    def check_socket(self, stream: socket.socket, *, expected_starttime: int | None = None) -> tuple[int, int, int]:
        if not hasattr(socket, "SO_PEERCRED"):
            raise RelayProtocolError("gateway_unavailable", 503)
        try:
            pid, uid, _gid = struct.unpack("3i", stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        except (OSError, struct.error):
            raise RelayProtocolError("integration_access_denied", 403) from None
        if uid != self.uid:
            raise RelayProtocolError("integration_access_denied", 403)
        first = self._unit()
        if pid != int(first["MainPID"]):
            raise RelayProtocolError("integration_access_denied", 403)
        starttime = self._proc_snapshot(pid, first["ControlGroup"])
        if starttime is None or (expected_starttime is not None and starttime != expected_starttime):
            raise RelayProtocolError("integration_access_denied", 403)
        # A restart between the first systemctl read and the request must not
        # turn an old socket peer into the new gateway instance.
        second = self._unit()
        if second["MainPID"] != first["MainPID"] or second["ControlGroup"] != first["ControlGroup"]:
            raise RelayProtocolError("integration_access_denied", 403)
        return pid, uid, starttime


class BindingStore:
    """Read the current root-owned binding on every request."""

    def __init__(self, path: os.PathLike[str] | str = BINDING_FILE,
                 *, require_root_owner: bool = True, expected_gid: int | None = None):
        self.path = Path(path)
        self.require_root_owner = require_root_owner
        self.expected_gid = expected_gid

    def read(self) -> dict[str, str]:
        try:
            parent = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                metadata = os.fstat(parent)
                if self.expected_gid is not None and (metadata.st_uid, metadata.st_gid,
                        stat.S_IMODE(metadata.st_mode)) != (0, self.expected_gid, 0o750):
                    raise ValueError
                fd = os.open(self.path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                with os.fdopen(fd, 'rb') as candidate:
                    metadata = os.fstat(candidate.fileno())
                    if (not stat.S_ISREG(metadata.st_mode) or stat.S_IMODE(metadata.st_mode) != BINDING_MODE
                            or self.require_root_owner and metadata.st_uid != 0
                            or self.expected_gid is not None and metadata.st_gid != self.expected_gid):
                        raise ValueError
                    raw = candidate.read(4097)
            finally:
                os.close(parent)
            if len(raw) > 4096:
                raise ValueError
            value = json.loads(raw)
        except (OSError, ValueError, RecursionError):
            raise RelayProtocolError("integration_access_denied", 403) from None
        if not isinstance(value, dict) or set(value) != {"actor_id", "chat", "sender"}:
            raise RelayProtocolError("integration_access_denied", 403)
        if any(not isinstance(value[key], str) or not value[key] for key in value):
            raise RelayProtocolError("integration_access_denied", 403)
        return value


class RelayService:
    """Validate one gateway frame and forward one C operation."""

    def __init__(self, *, binding: BindingStore | None = None,
                 gateway_peer: GatewayPeer | None = None,
                 binding_path: os.PathLike[str] | str | None = None,
                 settings_socket: os.PathLike[str] | str | None = None,
                 request_unix_fn: Callable[..., Any] | None = None,
                 shared: Any | None = None, timeout: float = DEFAULT_TIMEOUT,
                 require_private_socket: bool = True):
        self.shared = shared or _shared_contract()
        binding_path = binding_path or os.environ.get("DOERS_CHIEF_BINDING", os.fspath(BINDING_FILE))
        settings_socket = settings_socket or os.environ.get(
            "DOERS_CHIEF_SETTINGS_SOCKET", os.fspath(SETTINGS_SOCKET)
        )
        self.binding = binding or BindingStore(binding_path)
        self.gateway_peer = gateway_peer or GatewayPeer()
        self.settings_socket = Path(settings_socket)
        self.request_unix = request_unix_fn or partial(self.shared.request_unix,
                                                       peer_uid=SETTINGS_UID if require_private_socket else None)
        self.timeout = timeout
        self.require_private_socket = require_private_socket

    def _validate_message(self, raw: Any) -> Any:
        if not isinstance(raw, dict) or set(raw) != {"chat", "sender", "profile", "session", "message"}:
            raise RelayProtocolError("invalid_request", 400)
        if any(not isinstance(raw[name], str) or not raw[name] for name in raw):
            raise RelayProtocolError("invalid_request", 400)
        try:
            if any(not self.shared.is_identifier(raw[name]) for name in raw):
                raise ValueError
            if raw["profile"] != PROFILE_ID:
                raise ValueError
            if not self.shared.native_route(raw["chat"], raw["sender"]):
                raise ValueError
            return self.shared.NativeMessage(**raw)
        except (TypeError, ValueError, AttributeError):
            raise RelayProtocolError("integration_access_denied", 403) from None

    def _validate_private_listener(self) -> None:
        if not self.require_private_socket:
            return
        try:
            metadata = self.settings_socket.lstat()
        except OSError:
            raise RelayProtocolError("broker_unavailable", 503) from None
        mode = stat.S_IMODE(metadata.st_mode)
        # The C listener's peer check is the authority boundary.  The socket
        # must nevertheless be the mounted private listener, not the legacy
        # broker or a gateway-owned replacement.
        if (not stat.S_ISSOCK(metadata.st_mode) or metadata.st_uid != SETTINGS_UID or
                metadata.st_gid != GATEWAY_GID or mode != PRIVATE_SOCKET_MODE):
            raise RelayProtocolError("broker_unavailable", 503)

    def _wire(self, operation: str, message: Any, **fields: Any) -> dict[str, Any]:
        binding = self.binding.read()
        # An observed LID sender equals the provisioned private chat's LID.
        # Its mapping to a PN is the root-owned pair below, not part of the message.
        if (message.chat != binding["chat"] or message.sender not in (binding["sender"], message.chat)
                or message.profile != PROFILE_ID):
            raise RelayProtocolError("integration_access_denied", 403)
        try:
            binding_ok = (all(self.shared.is_identifier(binding[name])
                              for name in ("actor_id", "chat", "sender")) and
                          str(UUID(binding['actor_id'])) == binding['actor_id'] and
                          self.shared.direct_route(binding["chat"], binding["sender"]))
        except (TypeError, AttributeError, ValueError):
            binding_ok = False
        if not binding_ok:
            raise RelayProtocolError("integration_access_denied", 403)
        base = {
            "operation": operation,
            "organization_id": ORGANIZATION_ID,
            "agent_id": AGENT_ID,
            "profile_id": PROFILE_ID,
            "actor_id": binding["actor_id"],
            "context": self.shared.CONTEXT,
        }
        if operation == self.shared.TOOLS:
            if fields:
                raise RelayProtocolError("invalid_request", 400)
        elif operation == self.shared.READ:
            if set(fields) != {"tool_name", "arguments"}:
                raise RelayProtocolError("invalid_request", 400)
            if (not isinstance(fields["tool_name"], str) or
                    not self.shared.is_identifier(fields["tool_name"]) or
                    not isinstance(fields["arguments"], dict)):
                raise RelayProtocolError("invalid_request", 400)
            base.update(fields)
        elif operation == self.shared.CONNECTED_ACTION:
            if (set(fields) != ACTION_FIELDS or not isinstance(fields["arguments"], dict)
                    or not isinstance(fields["action"], (str, type(None))) or not isinstance(fields["text"], str)
                    or not isinstance(fields["shown"], list)):
                raise RelayProtocolError("invalid_request", 400)
            # One conversation: the private chat of the owner. The service checks what they said.
            base.update(action=fields["action"], arguments=fields["arguments"], turn={
                "conversation": "whatsapp", "message": message.message, "text": fields["text"][:1000], "shown": fields["shown"]})
        else:
            raise RelayProtocolError("integration_context_unsupported", 403)
        return base

    def handle(self, request: Mapping[str, Any], *, peer: socket.socket | None = None,
               peer_checked: bool = False) -> dict[str, Any]:
        if peer is not None and not peer_checked:
            self.gateway_peer.check_socket(peer)
        if not isinstance(request, dict) or set(request) not in (
                {"operation", "message"}, {"operation", "message", "tool_name", "arguments"},
                {"operation", "message"} | ACTION_FIELDS):
            raise RelayProtocolError("invalid_request", 400)
        operation = request.get("operation")
        if not isinstance(operation, str):
            raise RelayProtocolError("invalid_request", 400)
        expected = {self.shared.READ: {"tool_name", "arguments"}, self.shared.CONNECTED_ACTION: ACTION_FIELDS}.get(operation, set())
        if set(request) != {"operation", "message"} | expected:
            raise RelayProtocolError("invalid_request", 400)
        message = self._validate_message(request.get("message"))
        fields = {key: request[key] for key in expected}
        wire = self._wire(operation, message, **fields)
        self._validate_private_listener()
        try:
            result = self.request_unix(self.settings_socket, wire,
                                       ACTION_TIMEOUT if operation == self.shared.CONNECTED_ACTION else self.timeout)
        except Exception as exc:  # transport implementations expose RelayError
            raise _as_error(exc) from None
        if isinstance(result, dict) and set(result) == {"data"} and isinstance(result["data"], dict):
            result = result["data"]
        if not isinstance(result, dict):
            raise RelayProtocolError("integration_response_invalid", 503)
        return {"data": result}

    def handle_connection(self, stream: socket.socket) -> None:
        stream.settimeout(2)
        try:
            _, _, starttime = self.gateway_peer.check_socket(stream)
            request = _line_json(stream)
            # Re-read MainPID, cgroup and process starttime after the frame.
            # A gateway restart during a blocked read must not authorize the
            # frame that was emitted by the previous process instance.
            self.gateway_peer.check_socket(stream, expected_starttime=starttime)
            response = self.handle(request, peer_checked=True)
        except Exception as exc:
            error = _as_error(exc)
            response = {"error": {"code": error.code, "status": error.status}}
        with suppress(OSError):
            _json_line(stream, response)


def make_listener(path: os.PathLike[str] | str = RELAY_SOCKET, *, gid: int = GATEWAY_GID,
                  mode: int = 0o660, owner_uid: int | None = None) -> socket.socket:
    """Create the public relay socket; the unit owns its parent runtime dir."""
    socket_path = Path(path)
    if socket_path.exists() or socket_path.is_symlink():
        metadata = socket_path.lstat()
        if not stat.S_ISSOCK(metadata.st_mode):
            raise RuntimeError("relay socket path is not a socket")
        socket_path.unlink()
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(socket_path))
    os.chmod(socket_path, mode)
    if owner_uid is None:
        owner_uid = os.geteuid()
    if os.geteuid() == 0:
        os.chown(socket_path, owner_uid, gid)
    listener.listen(16)
    return listener


def serve(*, socket_path: os.PathLike[str] | str = RELAY_SOCKET,
          service: RelayService | None = None) -> None:
    relay = service or RelayService()
    listener = make_listener(socket_path)
    free = threading.BoundedSemaphore(MAX_CONNECTIONS)

    def attend(stream: socket.socket) -> None:
        try:
            with stream:
                relay.handle_connection(stream)
        finally:
            free.release()

    try:
        while True:
            # An action may take most of a minute; a quick reading does not wait behind it.
            free.acquire()
            stream, _ = listener.accept()
            threading.Thread(target=attend, args=(stream,), daemon=True).start()
    finally:
        listener.close()
        try:
            Path(socket_path).unlink()
        except FileNotFoundError:
            pass


if __name__ == "__main__":  # pragma: no cover - exercised by systemd, not unit tests
    private_gid = grp.getgrnam('doers-chief-wa-relay').gr_gid
    if (os.geteuid() in (0, GATEWAY_UID, SETTINGS_UID) or os.getegid() != GATEWAY_GID
            or private_gid in (0, GATEWAY_GID) or private_gid not in os.getgroups()):
        raise SystemExit('Invalid Chief WhatsApp relay service identity')
    binding_path = os.environ.get('DOERS_CHIEF_BINDING', os.fspath(BINDING_FILE))
    serve(service=RelayService(binding=BindingStore(binding_path, expected_gid=private_gid)))
