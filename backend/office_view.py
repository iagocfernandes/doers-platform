"""Allowlisted Office metadata. No session bodies, prompts, or runtime mutations."""
import copy
import json
import math
import os
import re
import socket
import stat
import struct
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from backend.hermes import iso_date
from backend.processes import safe_read

POLL_SECONDS = 15
MAX_RESPONSE = 512 * 1024
PROFILE_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,79}\Z')
KINDS = frozenset(('chat', 'cron', 'managed', 'side_agent', 'api', 'deferred', 'delegation'))


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


def profiles_config(entries):
    if not isinstance(entries, list) or len(entries) > 32:
        raise ValueError('Invalid Office profiles')
    result, ids = [], set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'id', 'name', 'role', 'department'}:
            raise ValueError('Invalid Office profile')
        if not isinstance(entry['id'], str) or not PROFILE_ID.fullmatch(entry['id']) or entry['id'] in ids:
            raise ValueError('Invalid Office profile ID')
        for field in ('name', 'role', 'department'):
            value = entry[field]
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 120 or any(ord(c) < 32 for c in value):
                raise ValueError('Invalid Office label')
        ids.add(entry['id'])
        result.append(dict(entry))
    return result


def query_active_work(home, profile, pid, timeout):
    """One fixed, read-only native verb; no caller can select a verb or socket."""
    path = home / 'gateway.sock'
    try:
        info = path.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != home.stat().st_uid:
            return None
        deadline = time.monotonic() + timeout
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
            stream.settimeout(timeout)
            stream.connect(str(path))
            if hasattr(socket, 'SO_PEERCRED'):
                peer_pid, peer_uid, _ = struct.unpack('3i', stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if peer_pid != pid or peer_uid != info.st_uid:
                    return None
            stream.sendall(json.dumps({'protocol': 1, 'id': 1, 'verb': 'active-work',
                                       'params': {'profile': profile}}).encode() + b'\n')
            raw = bytearray()
            while b'\n' not in raw and len(raw) <= MAX_RESPONSE:
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                stream.settimeout(left)
                chunk = stream.recv(min(65536, MAX_RESPONSE + 1 - len(raw)))
                if not chunk:
                    return None
                raw.extend(chunk)
            if len(raw) > MAX_RESPONSE:
                return None
            answer = json.loads(raw)
            return answer.get('result') if isinstance(answer, dict) and answer.get('ok') is True else None
    except (OSError, ValueError, TypeError):
        return None


def routine_stats(root, home):
    result = dict(available=False, total=None, enabled=None, paused=None, completed=None,
                  failed=None, next_run_at=None, last_run_at=None)
    try:
        data = json.loads(safe_read(root, home / 'cron' / 'jobs.json', 8 * 1024 * 1024))
        jobs = data.get('jobs') if isinstance(data, dict) else data
        if not isinstance(jobs, list) or len(jobs) > 10000 or any(not isinstance(j, dict) for j in jobs):
            return result
        # A shared store is never attributed to a named profile. Only that profile's own file is read.
        result.update(available=True, total=len(jobs), enabled=sum(j.get('enabled', True) is True for j in jobs),
                      paused=sum(j.get('enabled') is False or j.get('state') == 'paused' for j in jobs),
                      completed=sum(j.get('state') == 'completed' for j in jobs),
                      failed=sum(j.get('state') in ('error', 'failed') or j.get('last_status') in ('error', 'failed') for j in jobs))
        dates = [iso_date(j.get('next_run_at')) for j in jobs if j.get('enabled', True) is True and j.get('state') not in ('completed', 'cancelled', 'paused')]
        previous = [iso_date(j.get('last_run_at')) for j in jobs]
        result['next_run_at'] = min((d for d in dates if d), key=lambda d: datetime.fromisoformat(d).timestamp(), default=None)
        result['last_run_at'] = max((d for d in previous if d), key=lambda d: datetime.fromisoformat(d).timestamp(), default=None)
    except (OSError, ValueError, TypeError, UnicodeError):
        pass
    return result


class OfficeView:
    def __init__(self, home, profiles, query=None):
        self.home = Path(home)
        self.profiles = profiles_config(profiles)
        self.query = query or query_active_work
        self.lock = threading.Lock()
        self.cached = None
        self.cached_at = 0

    def snapshot(self):
        with self.lock:
            if self.cached is not None and time.monotonic() - self.cached_at < POLL_SECONDS:
                return copy.deepcopy(self.cached)
            self.cached = self._snapshot()
            self.cached_at = time.monotonic()
            return copy.deepcopy(self.cached)

    def _snapshot(self):
        now, deadline = time.time(), time.monotonic() + 5
        stamp, pid, served, fresh, freshness = None, None, set(), False, 'unknown'
        try:
            state = json.loads(safe_read(self.home, self.home / 'gateway_state.json', 128 * 1024))
            stamp = iso_date(state.get('updated_at'))
            pid = state.get('pid')
            if Path(state['hermes_home']) != self.home or type(pid) is not int or pid <= 1 or not stamp:
                raise ValueError('Invalid gateway scope')
            age = now - datetime.fromisoformat(stamp).timestamp()
            if age < -5:
                raise ValueError('Future heartbeat')
            freshness = 'fresh' if age < 180 else 'stale'
            os.kill(pid, 0)
            values = state.get('served_profiles')
            if not isinstance(values, list) or any(not isinstance(p, str) for p in values):
                raise ValueError('Invalid served profiles')
            served = set(values)
            fresh = freshness == 'fresh' and state.get('gateway_state') == 'running'
        except (OSError, ValueError, TypeError, KeyError):
            fresh, freshness = False, 'unknown'
        profiles = []
        for entry in self.profiles:
            profile_id = entry['id']
            profile_home = self.home if profile_id == 'default' else self.home / 'profiles' / profile_id
            # Refuse any symlink in a profile path before contacting the live authority.
            valid_home = profile_home.is_dir() and not any(p.is_symlink() for p in [self.home, self.home / 'profiles', profile_home])
            routines = routine_stats(self.home, profile_home) if valid_home else routine_stats(self.home, self.home / '__office_unavailable__')
            item = dict(entry, status='unknown', served=bool(profile_id in served), active_work_count=None,
                        active_work=[], observed_at=iso(now), last_activity_at=routines['last_run_at'],
                        routines=routines, capabilities={'chat': False, 'run': False})
            remaining = deadline - time.monotonic()
            if fresh and item['served'] and valid_home and remaining > 0:
                answer = self.query(self.home, profile_id, pid, min(.45, remaining))
                if (isinstance(answer, dict) and answer.get('profile') == profile_id and answer.get('pid') == pid and
                        isinstance(answer.get('active_work'), list) and type(answer.get('active_agents')) is int and
                        0 <= answer['active_agents'] <= 10000 and answer['active_agents'] == len(answer['active_work'])):
                    units = answer['active_work']
                    if all(isinstance(u, dict) and u.get('kind') in KINDS for u in units):
                        # Defense in depth for chat units: verify the native per-profile session namespace,
                        # then discard session/contact/tool identifiers from the public projection.
                        prefix = 'agent:main:' if profile_id == 'default' else f'agent:{profile_id}:'
                        if all(u.get('kind') != 'chat' or isinstance(u.get('session'), str) and u['session'].startswith(prefix) for u in units):
                            item['active_work_count'] = len(units)
                            item['status'] = 'working' if units else 'idle'
                            for unit in units:
                                elapsed = unit.get('elapsed_s')
                                elapsed = elapsed if type(elapsed) in (int, float) and math.isfinite(elapsed) and 0 <= elapsed <= 31536000 else None
                                item['active_work'].append({'kind': unit['kind'], 'state': 'running',
                                                            'elapsed_seconds': elapsed, 'started_at': iso(now - elapsed) if elapsed is not None else None})
            profiles.append(item)
        if freshness == 'fresh' and any(p['served'] and p['status'] == 'unknown' for p in profiles):
            freshness = 'unknown'
        return {'source': 'hermes-server', 'read_only': True, 'observed_at': iso(now), 'source_updated_at': stamp,
                'poll_interval_seconds': POLL_SECONDS, 'freshness': freshness,
                'runtime': {'status': 'running' if fresh else 'unknown', 'last_seen_at': stamp,
                            'source': 'gateway-state+control-socket'}, 'profiles': profiles,
                'summary': {'profiles': len(profiles), 'working': sum(p['status'] == 'working' for p in profiles),
                            'idle': sum(p['status'] == 'idle' for p in profiles), 'unknown': sum(p['status'] == 'unknown' for p in profiles),
                            'active_work_count': sum(p['active_work_count'] or 0 for p in profiles) if all(p['active_work_count'] is not None for p in profiles) else None},
                'capabilities': {'chat': False, 'run': False}}
