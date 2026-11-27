"""Private, unprivileged Hermes control service. Only explicit bound operations exist.

Run with Steve's managed Python, HERMES_HOME and Hermes source on PYTHONPATH.
No arbitrary paths, shell commands, run-now or message sending. Profile administration is opt-in;
its private runtime verb supplies new profile keys only to the local Office bridge.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import socket
import socketserver
import sqlite3
import struct
import time
from datetime import datetime, timezone
from uuid import UUID

from backend.hermes import HermesReader, SourceError
from backend.operations import BrokerError, JOB_ID, MAX_MESSAGE, validate_change, validate_routine_create
from backend.processes import process_payload, safe_read
from backend.memory_view import MemoryView, MemoryError, NODE_ID
from backend.office_view import OfficeView
from backend.agent_profiles import PROFILE


def control_fields(job):
    return {k: job.get(k) for k in ('name', 'enabled', 'state', 'schedule', 'timezone', 'paused_at')}

def revision(job):
    return hashlib.sha256(json.dumps(control_fields(job), sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class NativeCron:
    """Fail closed around Hermes' otherwise intentionally degrading lock policy."""
    def __init__(self):
        from cron import jobs
        self.jobs = jobs

    @contextlib.contextmanager
    def locked(self, home):
        jobs = self.jobs
        # Only this broker process is patched, never the gateway. Hermes nested lock
        # state is reused by pause/resume/update. Lock acquisition must succeed here.
        original = jobs._acquire_flock
        def strict(fd, _timeout):
            try:
                acquired = original(fd, 5)
            except OSError:
                raise BrokerError('lock_unavailable') from None
            if acquired is not True:
                raise BrokerError('lock_unavailable')
            strict.acquired = True
            return True
        strict.acquired = False
        jobs._acquire_flock = strict
        try:
            with jobs.use_cron_store(home), jobs._jobs_lock():
                # _jobs_lock can swallow open() errors. Prove this thread acquired
                # the OS lock before authorizing any store read or command.
                if not strict.acquired:
                    raise BrokerError('lock_unavailable')
                yield
        finally:
            jobs._acquire_flock = original

    def validate_create(self, change):
        self.jobs.parse_schedule(change['schedule']['expression'])

    def create(self, change, fingerprint):
        schedule = change['schedule']
        return self.jobs.create_job(
            name=change['name'], schedule=schedule['expression'], timezone=schedule['timezone'],
            prompt='Registro de validação do cron. Responda apenas com OK, sem usar ferramentas ou enviar mensagens.',
            repeat=1, deliver='local', failure_deliver='local', catch_up=False,
            attach_to_session=False, origin={'doers_create_fingerprint': fingerprint},
        )

    def mutate(self, job_id, change):
        jobs = self.jobs
        updates = {}
        if 'name' in change:
            updates['name'] = change['name'].strip()
        if 'schedule' in change:
            updates.update(schedule=jobs.parse_schedule(change['schedule']['expression']),
                           timezone=change['schedule']['timezone'])
        if updates:
            jobs.update_job(job_id, updates)
        if 'enabled' in change:
            if change['enabled']:
                jobs.resume_job(job_id)
            else:
                jobs.pause_job(job_id, reason='Pausada pela plataforma Doers')


class ControlBroker:
    def __init__(self, bindings, audit_file, native=None):
        self.bindings = {}
        self.offices = {}
        self.profile_managers = {}
        self.routine_creators = set()
        self.legacy_profiles = {}
        self.existing_profile_bindings = set()
        for entry in bindings:
            key = (str(UUID(entry['organization_id'])), str(UUID(entry['agent_id'])))
            home = Path(entry['hermes_home'])
            if not home.is_absolute() or key in self.bindings:
                raise ValueError('Invalid binding')
            if entry.get('routine_creation') is True:
                self.routine_creators.add(key)
            self.bindings[key] = HermesReader(home, entry.get('timezone') or 'America/Sao_Paulo')
            existing_homes = entry.get('existing_profile_homes')
            if existing_homes is not None:
                if entry.get('profile_management') is not True:
                    raise ValueError('Existing profiles require a profile manager')
                self.existing_profile_bindings.add(key)
            self.offices[key] = OfficeView(self.bindings[key].home, [] if existing_homes is not None else entry.get('office_profiles', []))
            self.legacy_profiles[key] = {'default'} | {p['id'] for p in self.offices[key].profiles}
            if entry.get('profile_management') is True:
                from backend.agent_profiles import AgentProfiles
                database = ':memory:' if str(audit_file) == ':memory:' else str(Path(audit_file).parent / ('profiles-' + key[1] + '.sqlite'))
                self.profile_managers[key] = AgentProfiles(home, database, profiles=entry.get('office_profiles', []), existing_homes=existing_homes)
        self.native = native
        self.audit = sqlite3.connect(audit_file, timeout=5, isolation_level=None, check_same_thread=False)
        self.audit.execute('PRAGMA journal_mode=WAL')
        self.audit.execute('CREATE TABLE IF NOT EXISTS commands (key TEXT PRIMARY KEY, digest TEXT NOT NULL, actor TEXT NOT NULL, organization TEXT NOT NULL, agent TEXT NOT NULL, job TEXT NOT NULL, before_json TEXT NOT NULL, after_json TEXT, status TEXT NOT NULL, observed_at TEXT NOT NULL)')

    def profile_reader(self, key, profile_id):
        root = self.bindings[key]
        if profile_id is None:
            return root
        manager = self.profile_managers.get(key)
        allowed = manager.ids() if manager else self.legacy_profiles[key]
        if not isinstance(profile_id, str) or profile_id not in allowed:
            raise BrokerError('not_found', 404)
        if profile_id == 'default':
            return root
        # Only server-registered names can select a home; never follow a profile symlink.
        home = root.home / 'profiles' / profile_id
        if not PROFILE.fullmatch(profile_id) or any(path.is_symlink() for path in (root.home, root.home / 'profiles', home)):
            raise BrokerError('not_found', 404)
        if not home.is_dir() or home.resolve() != home:
            raise BrokerError('not_found', 404)
        return HermesReader(home, root.timezone)

    @contextlib.contextmanager
    def profile_scope(self, key, profile_id):
        if profile_id is None or profile_id == 'default':
            yield
            return
        manager = self.profile_managers.get(key)
        if manager:
            with manager.native.scope(profile_id):
                yield
            return
        from hermes_constants import get_process_hermes_home, set_hermes_home_override, reset_hermes_home_override
        if Path(get_process_hermes_home()).resolve() != self.bindings[key].home:
            raise BrokerError('profile_unavailable', 503)
        token = set_hermes_home_override(self.profile_reader(key, profile_id).home)
        try:
            yield
        finally:
            reset_hermes_home_override(token)

    def snapshot(self, reader, empty_missing=False, can_create=False):
        try:
            jobs, updated_at = reader._read_store()
        except SourceError as exc:
            if not (empty_missing or can_create) or exc.code != 'source_not_found':
                raise
            return {'source': 'hermes-server', 'read_only': not can_create, 'observed_at': datetime.now(timezone.utc).isoformat(),
                    'source_updated_at': None, 'timezone': reader.timezone, 'routines': [],
                    'capabilities': {'toggle': False, 'edit': False, 'run': False, 'create_routines': can_create}}
        routines = []
        for job in jobs:
            item = reader._routine(job)
            terminal = job.get('state') in ('completed', 'cancelled')
            item.update(revision=revision(job), capabilities={'toggle': not terminal, 'edit': not terminal, 'run': False})
            routines.append(item)
        return {'source': 'hermes-server', 'read_only': False, 'observed_at': datetime.now(timezone.utc).isoformat(),
                'source_updated_at': updated_at, 'timezone': reader.timezone, 'routines': routines,
                'capabilities': {'toggle': True, 'edit': True, 'run': False, 'create_routines': can_create}}

    def request(self, operation, organization_id, agent_id, **kwargs):
        key = (organization_id, agent_id)
        reader = self.bindings.get(key)
        if reader is None:
            raise BrokerError('not_found', 404)
        existing_only = key in self.existing_profile_bindings
        if existing_only:
            # These homes were mounted for profile editing. Keep the prior root
            # cron controls and do not expose other private data from the mounts.
            if operation not in ('profiles_list', 'profiles_patch', 'snapshot', 'mutate', 'routine_create'):
                raise BrokerError('not_found', 404)
            if kwargs.get('profile_id') not in (None, 'default') and operation != 'profiles_patch':
                raise BrokerError('not_found', 404)
        scoped = operation in ('snapshot', 'memory', 'memory_mutate', 'processes', 'runtime', 'mutate', 'routine_create')
        profile_id = kwargs.pop('profile_id', None) if scoped else None
        if scoped:
            reader = self.profile_reader((organization_id, agent_id), profile_id)
        empty_missing = profile_id not in (None, 'default')
        can_create = key in self.routine_creators and profile_id in ('default', None)
        if operation == 'snapshot' and not kwargs:
            return self.snapshot(reader, empty_missing, can_create)
        if operation == 'routine_create':
            if not can_create:
                raise BrokerError('not_found', 404)
            return self.create_routine(reader, key, kwargs)

        if operation == 'memory' and not kwargs:
            return MemoryView(reader.home).snapshot(editable=True)
        if operation == 'memory_mutate':
            with self.profile_scope((organization_id, agent_id), profile_id):
                return self.mutate_memory(reader, organization_id, agent_id, kwargs, profile_id)
        if operation == 'processes' and not kwargs:
            return process_payload(reader.home)
        if operation.startswith('profiles_'):
            manager = self.profile_managers.get((organization_id, agent_id))
            if operation == 'profiles_provider_registry' and not kwargs:
                return {'profiles': manager.ids() if manager else sorted(self.legacy_profiles[(organization_id, agent_id)])}
            if manager is None:
                raise BrokerError('profiles_not_configured', 503)
            if operation == 'profiles_list' and not kwargs:
                return manager.list()
            if operation == 'profiles_runtime' and not kwargs:
                # Private service-to-service data; no public HTTP operation can select this verb.
                return {'profiles': [p['id'] for p in manager.summary()], 'api_keys': manager.private_keys()}
            if operation == 'profiles_create' and set(kwargs) == {'body', 'actor_id'}:
                manager.create(kwargs['body'], kwargs['actor_id'])
            elif operation == 'profiles_patch' and set(kwargs) == {'body', 'actor_id', 'profile_id'}:
                manager.patch(kwargs['profile_id'], kwargs['body'], kwargs['actor_id'])
            elif operation == 'profiles_visibility' and set(kwargs) == {'body', 'actor_id'}:
                manager.set_visibility(kwargs['body'], kwargs['actor_id'])
            else:
                raise BrokerError('invalid_change', 400)
            return manager.list()
        if operation == 'office' and not kwargs:
            office = self.offices[(organization_id, agent_id)]
            manager = self.profile_managers.get((organization_id, agent_id))
            if manager is None:
                return office.snapshot()
            metadata = manager.summary()
            live = [{k: p[k] for k in ('id', 'name', 'role', 'department')} for p in metadata]
            if live != office.profiles:
                office.profiles = live
                office.cached = None
            result = office.snapshot()
            values = {p['id']: p for p in metadata}
            result['profiles'] = [p | {k: values[p['id']][k] for k in ('name', 'role', 'department', 'appearance', 'visible') if k in values[p['id']]} for p in result['profiles']]
            result['capabilities']['manage_profiles'] = True
            return result
        if operation == 'runtime' and not kwargs:
            try:
                agent = reader.agents()['agents'][0]
            except SourceError as exc:
                if not (empty_missing or can_create) or exc.code != 'source_not_found':
                    raise
                agent = {'runtime_status': 'unknown', 'scheduler_last_seen_at': None}
            connections = [{'kind': 'hermes', 'label': 'Hermes', 'status': 'observed',
                            'detail': 'Cadastro operacional acessível por conexão privada.'}]
            try:
                state = json.loads(safe_read(reader.home, reader.home / 'gateway_state.json', 128 * 1024))
                stamp = datetime.fromisoformat(state['updated_at'].replace('Z', '+00:00')).timestamp()
                fresh = -5 <= time.time() - stamp < 180 and Path(state['hermes_home']).resolve() == reader.home
                pid = state.get('pid')
                if type(pid) is not int or pid <= 1:
                    fresh = False
                else:
                    try:
                        os.kill(pid, 0)
                    except OSError:
                        fresh = False
                platforms = state.get('platforms') or {}
                if not isinstance(platforms, dict):
                    platforms = {}
                for kind in ('whatsapp', 'telegram', 'discord', 'slack', 'email'):
                    item = platforms.get(kind)
                    if isinstance(item, dict):
                        connected = fresh and item.get('state') == 'connected'
                        connections.append({'kind': kind, 'label': kind.capitalize(),
                                            'status': 'observed' if connected else 'unknown',
                                            'detail': 'Conexão confirmada recentemente pelo Hermes.' if connected else 'Sem confirmação recente de conexão.'})
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                pass
            if len(connections) == 1:
                connections.append({'kind': 'channels', 'label': 'Canais de atendimento', 'status': 'unknown',
                                    'detail': 'Sem confirmação recente das sessões dos canais.'})
            return {'source': 'hermes-server', 'observed_at': datetime.now(timezone.utc).isoformat(),
                    'scheduler': {'status': agent['runtime_status'], 'last_seen_at': agent['scheduler_last_seen_at']},
                    'connections': connections,
                    'capabilities': {'toggle_routines': not (empty_missing and not (reader.home / 'cron' / 'jobs.json').exists()), 'edit_routines': not (empty_missing and not (reader.home / 'cron' / 'jobs.json').exists()), 'run_routines': False,
                                     'toggle_processes': False, 'edit_agent': False, 'manage_connections': False}}
        if operation != 'mutate' or set(kwargs) != {'job_id', 'actor_id', 'change'}:
            raise BrokerError('invalid_change', 400)
        job_id, actor, change = kwargs['job_id'], kwargs['actor_id'], kwargs['change']
        try:
            if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
                raise ValueError('id')
            actor = str(UUID(actor))
            validate_change(change)
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        digest = hashlib.sha256(json.dumps([organization_id, agent_id, job_id, actor, change] + ([profile_id] if profile_id is not None else []), sort_keys=True).encode()).hexdigest()
        if empty_missing and not (reader.home / 'cron' / 'jobs.json').exists():
            raise BrokerError('not_found', 404)
        native = self.native or NativeCron()
        with native.locked(reader.home):
            existing = self.audit.execute('SELECT digest,status FROM commands WHERE key=?', (change['idempotency_key'],)).fetchone()
            if existing:
                if existing[0] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                if existing[1] != 'done':
                    raise BrokerError('pending_command', 409)
                return self.snapshot(reader, empty_missing, can_create) | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': True}}
            jobs, _ = reader._read_store()
            before = next((j for j in jobs if j['id'] == job_id), None)
            if before is None:
                raise BrokerError('not_found', 404)
            if revision(before) != change['revision']:
                raise BrokerError('stale_revision', 409)
            if before.get('state') in ('completed', 'cancelled'):
                raise BrokerError('routine_terminal', 409)
            # Validate parsed schedule before any mutation. The native helper validates again.
            try:
                if 'schedule' in change and hasattr(native, 'jobs'):
                    native.jobs.parse_schedule(change['schedule']['expression'])
            except (ValueError, TypeError):
                raise BrokerError('invalid_change', 400) from None
            self.audit.execute('INSERT INTO commands VALUES (?,?,?,?,?,?,?,?,?,?)',
                               (change['idempotency_key'], digest, actor, organization_id, agent_id, job_id,
                                json.dumps(control_fields(before), sort_keys=True), None, 'pending', datetime.now(timezone.utc).isoformat()))
            try:
                effective = dict(change)
                if 'enabled' in effective and effective['enabled'] == before.get('enabled', True) and ((effective['enabled'] and before.get('state') != 'paused') or (not effective['enabled'] and before.get('state') == 'paused')):
                    del effective['enabled']
                if 'name' in effective and effective['name'].strip() == before.get('name'):
                    del effective['name']
                if 'schedule' in effective and effective['schedule']['expression'].strip() == before.get('schedule', {}).get('expr') and effective['schedule']['timezone'] == (before.get('timezone') or reader.timezone):
                    del effective['schedule']
                if set(effective).intersection({'enabled', 'name', 'schedule'}):
                    native.mutate(job_id, effective)
                result = self.snapshot(reader, empty_missing, can_create)
                after = next(r for r in result['routines'] if r['id'] == job_id)
                if 'enabled' in change and after['enabled'] != change['enabled']:
                    raise BrokerError('readback_failed')
                if 'name' in change and after['name'] != change['name'].strip():
                    raise BrokerError('readback_failed')
                if 'schedule' in change and (after['schedule']['expression'] != change['schedule']['expression'].strip() or after['schedule']['timezone'] != change['schedule']['timezone']):
                    raise BrokerError('readback_failed')
                self.audit.execute('UPDATE commands SET after_json=?,status=? WHERE key=?',
                                   (json.dumps({k: after[k] for k in ('name', 'enabled', 'state', 'schedule', 'revision')}, sort_keys=True), 'done', change['idempotency_key']))
                return result | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': False}}
            except (ValueError, TypeError):
                raise BrokerError('invalid_change', 400) from None


    def create_routine(self, reader, scope, kwargs):
        try:
            if set(kwargs) != {'body', 'actor_id'}:
                raise ValueError
            actor = str(UUID(kwargs['actor_id']))
            change = validate_routine_create(kwargs['body'])
        except (TypeError, ValueError, AttributeError):
            raise BrokerError('invalid_change', 400) from None

        key = change['idempotency_key']
        digest = hashlib.sha256(json.dumps(['routine_create', *scope, actor, change], sort_keys=True).encode()).hexdigest()
        native = self.native or NativeCron()
        with native.locked(reader.home):
            existing = self.audit.execute('SELECT digest,job,status FROM commands WHERE key=?', (key,)).fetchone()
            if existing:
                if existing[0] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                job_id = existing[1]
                if existing[2] != 'done':
                    # The origin is stored with the job by Hermes, under the same
                    # lock. Recover a completed write without repeating creation.
                    jobs, _ = reader._read_store()
                    matches = [job['id'] for job in jobs
                               if job.get('origin') == {'doers_create_fingerprint': digest}]
                    if len(matches) != 1:
                        raise BrokerError('pending_command', 409)
                    job_id, = matches
            else:
                try:
                    native.validate_create(change)
                except (TypeError, ValueError):
                    raise BrokerError('invalid_change', 400) from None
                self.audit.execute('INSERT INTO commands VALUES (?,?,?,?,?,?,?,?,?,?)',
                                   (key, digest, actor, *scope, '', '{}', None, 'pending', datetime.now(timezone.utc).isoformat()))
                try:
                    job_id = native.create(change, digest)['id']
                except (TypeError, ValueError):
                    raise BrokerError('invalid_change', 400) from None
            result = self.snapshot(reader, can_create=True)
            item = next((row for row in result['routines'] if row['id'] == job_id), None)
            if item is None:
                raise BrokerError('not_found' if existing else 'readback_failed', 404 if existing else 503)
            self.audit.execute('UPDATE commands SET job=?,after_json=?,status=? WHERE key=?',
                               (job_id, json.dumps(item, sort_keys=True), 'done', key))
            result['command'] = {'id': key, 'status': 'applied', 'job_id': job_id, 'replayed': existing is not None}
            return result

    def mutate_memory(self, reader, organization_id, agent_id, kwargs, profile_id=None):
        if set(kwargs) != {'node_id', 'actor_id', 'change'}:
            raise BrokerError('invalid_change', 400)
        change, node_id = kwargs['change'], kwargs['node_id']
        try:
            actor = str(UUID(kwargs['actor_id']))
            if (not isinstance(change, dict) or set(change) != {'text', 'revision', 'idempotency_key'} or
                    not isinstance(node_id, str) or not NODE_ID.fullmatch(node_id) or change['revision'] != node_id or
                    str(UUID(change['idempotency_key'])) != change['idempotency_key'] or
                    not isinstance(change['text'], str) or not 1 <= len(change['text']) <= 12000):
                raise ValueError('change')
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        digest = hashlib.sha256(json.dumps([organization_id, agent_id, node_id, actor, change] + ([profile_id] if profile_id is not None else []), sort_keys=True).encode()).hexdigest()
        existing = self.audit.execute('SELECT digest,status FROM commands WHERE key=?', (change['idempotency_key'],)).fetchone()
        view = MemoryView(reader.home)
        if existing:
            if existing[0] != digest:
                raise BrokerError('idempotency_conflict', 409)
            if existing[1] != 'done':
                raise BrokerError('pending_command', 409)
            return view.snapshot(editable=True) | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': True}}
        entries = view.snapshot()['entries']
        before = next((entry for entry in entries if entry['id'] == node_id), None)
        if before is None:
            raise MemoryError('stale_revision', 409)
        # Private audit records the revisions/hash, never the memory body.
        self.audit.execute('INSERT INTO commands VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (change['idempotency_key'], digest, actor, organization_id, agent_id, node_id,
                            json.dumps({'revision': node_id}), None, 'pending', datetime.now(timezone.utc).isoformat()))
        result = view.edit(node_id, change['text'], change['revision'])
        self.audit.execute('UPDATE commands SET after_json=?,status=? WHERE key=?',
                           (json.dumps({'content_sha256': hashlib.sha256(change['text'].strip().encode()).hexdigest()}), 'done', change['idempotency_key']))
        return result | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': False}}


def serve(broker, socket_path, peer_uid):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(12)
            if hasattr(socket, 'SO_PEERCRED'):
                _, uid, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != peer_uid:
                    return
            try:
                raw = self.rfile.readline(393217)
                if len(raw) > 393216 or not raw.endswith(b'\n'):
                    raise BrokerError('invalid_change', 400)
                body = json.loads(raw)
                if not isinstance(body, dict):
                    raise BrokerError('invalid_change', 400)
                large_operations = ('office_work_create', 'office_work_update', 'office_work_blocks_patch',
                                    'office_work_workspace_pages_create', 'office_work_workspace_pages_update',
                                    'office_work_workspace_databases_create', 'office_work_workspace_databases_update',
                                    'office_work_workspace_databases_record_create', 'office_work_workspace_databases_record_update',
                                    'office_work_workspace_databases_view_create', 'office_work_workspace_databases_view_update')
                if len(raw) > 16384 and body.get('operation') not in large_operations:
                    raise BrokerError('invalid_change', 400)
                result = {'data': broker.request(**body)}
            except SourceError as exc:
                result = {'error': {'code': exc.code, 'status': getattr(exc, 'status', 503)}}
            except Exception:
                result = {'error': {'code': 'broker_unavailable', 'status': 503}}
            encoded = json.dumps(result, separators=(',', ':'), ensure_ascii=False).encode()
            if len(encoded) > MAX_MESSAGE - 1:
                encoded = b'{"error":{"code":"response_too_large","status":503}}'
            self.wfile.write(encoded + b'\n')
    path = Path(socket_path)
    if path.exists():
        if not path.is_socket():
            raise ValueError('Socket path occupied')
        path.unlink()
    with socketserver.UnixStreamServer(str(path), Handler) as server:
        path.chmod(0o660)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bindings', required=True)
    parser.add_argument('--socket', required=True)
    parser.add_argument('--audit', required=True)
    parser.add_argument('--peer-uid', type=int, default=999)
    args = parser.parse_args()
    os.umask(0o077)
    entries = json.loads(Path(args.bindings).read_text())
    # This service is intended for one Hermes profile context. Config/skills helpers
    # must never be silently rebound across homes inside a long-running process.
    if len({str(Path(e['hermes_home']).resolve()) for e in entries}) != 1:
        raise ValueError('One Hermes home per broker')
    if Path(os.environ.get('HERMES_HOME', '')).resolve() != Path(entries[0]['hermes_home']).resolve():
        raise ValueError('HERMES_HOME must match binding')
    serve(ControlBroker(entries, args.audit), args.socket, args.peer_uid)

if __name__ == '__main__':
    main()
