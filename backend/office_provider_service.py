"""Provider lifecycle per Office identity (organization, bound parent agent, profile).

Additive service: the original isolated customer provider broker is unchanged.
Each profile has a separate durable attempt store and native own-home writes.
"""
import argparse
import json
import os
from pathlib import Path
import re
import threading
import hashlib

from fastapi import HTTPException
from backend.office_computer import CAPABILITY_OPERATION, FRAME_OPERATION, PROFILE_ID as COMPUTER_PROFILE_ID, HermesComputerFrame
from backend.operations import BrokerError, OperationClient
from backend.platform import Settings, SupabaseGateway
from backend.provider_native import NativeProviderAdapter
from backend.provider_service import ProviderBroker, ProviderClient, ProviderError, serve, uuid

PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
UNSET_PROFILE = object()


class OfficeProviderClient(ProviderClient):
    """Explicit transport marker; isolated customer clients never accept profile selectors."""
    supports_profiles = True
    operation_timeouts = ProviderClient.operation_timeouts | {CAPABILITY_OPERATION: 1}

    def computer_enabled(self, organization_id, agent_id):
        try:
            result = OperationClient.request(self, CAPABILITY_OPERATION, organization_id, agent_id,
                                             profile_id=COMPUTER_PROFILE_ID)
            return result.get('enabled') is True
        except BrokerError:
            return False

    def computer_frame(self, organization_id, agent_id, requester_token):
        return OperationClient.request(self, FRAME_OPERATION, organization_id, agent_id,
                                       profile_id=COMPUTER_PROFILE_ID, requester_token=requester_token)


def checked_profile_id(value):
    if not isinstance(value, str) or not PROFILE.fullmatch(value):
        raise ProviderError('not_found', 404)
    return value


class ControlProfileRegistry:
    def __init__(self, socket_path):
        path = Path(socket_path)
        if not path.is_absolute():
            raise ValueError('Invalid control socket')
        self.control = OperationClient(path)

    def __call__(self, organization_id, agent_id):
        data = self.control.request('profiles_provider_registry', organization_id, agent_id)
        values = data.get('profiles')
        if (set(data) != {'profiles'} or not isinstance(values, list) or not 1 <= len(values) <= 32 or
                len(set(values)) != len(values) or any(not isinstance(p, str) or not PROFILE.fullmatch(p) for p in values)):
            raise ProviderError('provider_unavailable', 503)
        return frozenset(values)


class ProfileProviderBroker(ProviderBroker):
    def __init__(self, *args, authorize_profile, **kwargs):
        self.authorize_profile = authorize_profile
        super().__init__(*args, **kwargs)

    def _authorize(self, operation, key, actor, requester_token):
        result = super()._authorize(operation, key, actor, requester_token)
        # Called both before requests and inside the guarded native activation lock.
        # Deleting/revoking a profile while OAuth is pending prevents late activation.
        self.authorize_profile()
        return result


class OfficeProviderBroker:
    def __init__(self, bindings, audit_directory, registry, native=None, gateway=None, timeout=900, computer_frame=None):
        if not isinstance(bindings, list):
            raise ValueError('Invalid Office provider bindings')
        self.bindings = {}
        computer_bindings = set()
        homes = []
        for entry in bindings:
            if (not isinstance(entry, dict) or set(entry) - {'computer_view_profile'} !=
                    {'organization_id', 'agent_id', 'hermes_home', 'allow_provider_changes'}):
                raise ValueError('Invalid Office provider binding')
            key = (uuid(entry['organization_id']), uuid(entry['agent_id']))
            home = Path(entry['hermes_home'])
            if (entry['allow_provider_changes'] is not True or not home.is_absolute() or home.is_symlink() or
                    home != home.resolve() or not home.is_dir() or key in self.bindings or
                    any(home == h or home in h.parents or h in home.parents for h in homes)):
                raise ValueError('Invalid Office provider root')
            homes.append(home)
            self.bindings[key] = home
            if entry.get('computer_view_profile') == COMPUTER_PROFILE_ID:
                computer_bindings.add(key)
        self.computer_binding = next(iter(computer_bindings)) if len(computer_bindings) == 1 else None
        self.audit_directory = Path(audit_directory)
        if not self.audit_directory.is_absolute() or not self.audit_directory.is_dir() or self.audit_directory.is_symlink():
            raise ValueError('Invalid Office provider state directory')
        self.registry, self.gateway = registry, gateway
        self.native = native or NativeProviderAdapter()
        self.computer_frame = computer_frame or HermesComputerFrame()
        self.timeout, self.children, self.lock = timeout, {}, threading.RLock()

    def _allowed(self, key, pid):
        try:
            allowed = self.registry(*key)
        except ProviderError:
            raise
        except Exception:
            raise ProviderError('provider_unavailable', 503) from None
        if (not isinstance(allowed, (list, set, frozenset, tuple)) or len(allowed) > 32 or
                any(not isinstance(p, str) or not PROFILE.fullmatch(p) for p in allowed)):
            raise ProviderError('provider_unavailable', 503)
        if pid not in allowed:
            raise ProviderError('not_found', 404)
        root = self.bindings[key]
        home = root if pid == 'default' else root / 'profiles' / pid
        if not home.is_dir() or home.is_symlink() or home != home.resolve() or (root / 'profiles').is_symlink():
            raise ProviderError('not_found', 404)
        if isinstance(self.native, NativeProviderAdapter):
            try:
                self.native._home(dict(hermes_home=str(home), hermes_root=str(root), profile_id=pid, home_mode='office_profile'))
            except Exception:
                raise ProviderError('provider_unavailable', 503) from None

    def _child(self, key, pid):
        if key not in self.bindings:
            raise ProviderError('provider_not_configured', 503)
        self._allowed(key, pid)
        identity = (*key, pid)
        with self.lock:
            if identity not in self.children:
                root = self.bindings[key]
                home = root if pid == 'default' else root / 'profiles' / pid
                if (not home.is_dir() or home.is_symlink() or home != home.resolve() or (root / 'profiles').is_symlink()):
                    raise ProviderError('not_found', 404)
                # The filename is derived only from the full server-authorized composite ID.
                identifier = hashlib.sha256(':'.join(identity).encode()).hexdigest()
                audit = self.audit_directory / (identifier + '.sqlite')
                child = ProfileProviderBroker([dict(organization_id=key[0], agent_id=key[1],
                    hermes_home=str(home), allow_provider_changes=True)], audit, native=self.native,
                    timeout=self.timeout, gateway=self.gateway,
                    authorize_profile=lambda: self._allowed(key, pid))
                child.bindings[key] = dict(hermes_home=str(home), hermes_root=str(root), profile_id=pid, home_mode='office_profile')
                child.audit.execute('INSERT OR REPLACE INTO provider_meta VALUES (?,?)', ('office_identity', json.dumps(identity)))
                audit.chmod(0o600)
                self.children[identity] = child
            return self.children[identity]

    def _computer_snapshot(self, key, requester_token):
        if self.gateway is None:
            raise ProviderError('computer_unavailable')
        if not isinstance(requester_token, str):
            raise ProviderError('session_required', 401)
        try:
            user, token = self.gateway.verify('Bearer ' + requester_token)
            rows = self.gateway.agents(user, token, *key)
            if len(rows) != 1 or (rows[0].get('organization_id'), rows[0].get('id')) != key:
                raise ProviderError('not_found', 404)
            roles = {m.get('role') for m in self.gateway.memberships(user, token, key[0])
                     if m.get('organization_id') == key[0]}
            if not roles.intersection({'owner', 'operator'}):
                raise ProviderError('computer_access_required', 403)
            self._allowed(key, COMPUTER_PROFILE_ID)
            return self.computer_frame(self.bindings[key])
        except HTTPException as exc:
            code = exc.detail.get('code') if isinstance(exc.detail, dict) else None
            raise ProviderError(code if code in ('session_required', 'session_invalid', 'not_found') else 'computer_unavailable',
                                exc.status_code) from None
        except ProviderError:
            raise
        except BrokerError:
            raise ProviderError('computer_unavailable') from None

    def request(self, operation, organization_id, agent_id, actor_id=None, requester_token=None, profile_id=UNSET_PROFILE, **kwargs):
        if operation in (CAPABILITY_OPERATION, FRAME_OPERATION):
            key = (uuid(organization_id), uuid(agent_id))
            if key != self.computer_binding or profile_id != COMPUTER_PROFILE_ID:
                raise ProviderError('not_found', 404)
            if actor_id is not None or kwargs:
                raise ProviderError('invalid_change', 400)
            if operation == CAPABILITY_OPERATION:
                if requester_token is not None:
                    raise ProviderError('invalid_change', 400)
                return {'enabled': True}
            return self._computer_snapshot(key, requester_token)
        profile_id = 'default' if profile_id is UNSET_PROFILE else profile_id
        key, pid = (uuid(organization_id), uuid(agent_id)), checked_profile_id(profile_id)
        # No client native binding, root, home-mode or profile path enters this boundary.
        child = self._child(key, pid)
        result = child.request(operation, *key, actor_id=actor_id, requester_token=requester_token, **kwargs)
        return dict(result, profile_id=pid)

    def close(self):
        for child in self.children.values():
            child.audit.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bindings', required=True)
    parser.add_argument('--socket', required=True)
    parser.add_argument('--audit-directory', required=True)
    parser.add_argument('--control-socket', required=True)
    parser.add_argument('--peer-uid', required=True, type=int)
    parser.add_argument('--source', required=True)
    parser.add_argument('--python', required=True)
    parser.add_argument('--supabase-url', required=True)
    parser.add_argument('--publishable-key', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    path = Path(args.bindings)
    socket = Path(args.socket)
    if (not path.is_absolute() or path.is_symlink() or path.stat().st_size > 1024 * 1024 or
            not socket.is_absolute() or socket.exists() or socket.is_symlink()):
        raise ValueError('Invalid Office provider service paths')
    settings = Settings(mode='supabase', supabase_url=args.supabase_url, supabase_key=args.publishable_key)
    if not settings.configured:
        raise ValueError('Provider authorization must be configured')
    native = NativeProviderAdapter(hermes_source=args.source, python_executable=args.python)
    broker = OfficeProviderBroker(json.loads(path.read_text()), args.audit_directory,
        ControlProfileRegistry(args.control_socket), native=native, gateway=SupabaseGateway(settings))
    serve(broker, args.socket, args.peer_uid)


if __name__ == '__main__':
    main()
