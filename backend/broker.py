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
import re
import signal
import socket
import socketserver
import sqlite3
import struct
import threading
import time
from datetime import datetime, timezone
from uuid import UUID

from backend.hermes import HermesReader, SourceError
from backend.operations import BrokerError, JOB_ID, MAX_MESSAGE, validate_change
from backend.service_protocol import CONTROL_OPERATIONS, CONTROL_PROTOCOL
from backend.whatsapp_integration_ingress import WHATSAPP_PRIVATE
from backend.processes import clean, process_payload, safe_read
from backend.memory_view import MemoryView, MemoryError, NODE_ID, SECTIONS as MEMORY_SECTIONS, native_memory_capabilities
from backend.office_view import OfficeView
from backend.agent_profiles import PROFILE
from backend.profile_config_lock import profile_config_lock
from backend.agent_admin import (MAX_ROUTINES, MAX_STORED_PROMPT, PROCESS_ID, NativeSkillConfig, native_cron_create, native_cron_remove, native_cron_run,
                                 toggled_skills, validate_process_activation, validate_routine_create,
                                 validate_routine_remove)
from backend.agent_learnings import (ENTRY_ID, SKILL_NAME, Learnings, NativeSkillHistory, people, skill_of,
                                     validate_learning_action)
from backend.routine_runs import runs_of
from backend.official_rules import (NativeRules, OfficialRules, create_tables, official_skills, shared_with,
                                    skill_of_rule, validate_rule_action)


RUN = re.compile(r'run_[a-f0-9]{32}')
# What someone may ask of a routine has 8,000 characters, up to four bytes each.
ROUTINE_TEXT = ('routine_create', 'mutate', 'office_channel_routine_create', 'office_channel_routine_update', 'office_channel_routine_test')


def executed_model(home, run_id):
    """Provider and model in Hermes' committed receipt of one completed API run, or an empty dict.

    Hermes omits them from GET /v1/runs. Nothing else in the receipt leaves this function.
    """
    database = home / 'state.db'
    if database.is_symlink() or not database.is_file():
        return {}
    try:
        with contextlib.closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
            rows = db.execute('''
                SELECT json_extract(m.value, '$.result.provider'), json_extract(m.value, '$.result.model')
                FROM session_admissions a
                JOIN state_meta m ON m.key = 'gateway.admission.result.v1.' || a.admission_id
                WHERE a.principal_id = 'api' AND a.request_id = ?
                  AND a.status = 'terminal' AND a.outcome = 'completed' ''', (run_id,)).fetchmany(2)
    except sqlite3.Error:
        return {}
    if len(rows) != 1 or any(not isinstance(value, str) or not 1 <= len(value) <= 256 for value in rows[0]):
        return {}
    return dict(zip(('provider', 'model'), rows[0]))


def control_fields(job):
    return {k: job.get(k) for k in ('name', 'enabled', 'state', 'schedule', 'timezone', 'paused_at')}

def revision(job):
    # The text of the routine counts as a change, but only its digest is used: the audit never stores it.
    prompt = hashlib.sha256(str(job.get('prompt') or '').encode()).hexdigest()
    return hashlib.sha256(json.dumps(control_fields(job) | {'prompt': prompt}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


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

    def mutate(self, job_id, change):
        jobs = self.jobs
        updates = {}
        if 'name' in change:
            updates['name'] = change['name'].strip()
        if 'prompt' in change:
            updates['prompt'] = change['prompt'].strip()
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

    def create(self, spec):
        return native_cron_create(self.jobs, spec)

    def remove(self, job_id):
        native_cron_remove(self.jobs, job_id)

    def run(self, job_id):
        native_cron_run(self.jobs, job_id)


class ControlBroker:
    def __init__(self, bindings, audit_file, native=None, skill_config=None):
        self.bindings = {}
        self.offices = {}
        self.profile_managers = {}
        self.legacy_profiles = {}
        # Production (Fazenda): bindings that only mount existing profile homes for editing.
        self.existing_profile_bindings = set()
        for entry in bindings:
            key = (str(UUID(entry['organization_id'])), str(UUID(entry['agent_id'])))
            home = Path(entry['hermes_home'])
            if not home.is_absolute() or key in self.bindings:
                raise ValueError('Invalid binding')
            home = home.resolve()
            if any(home == other.home or home in other.home.parents or other.home in home.parents
                   for other in self.bindings.values()):
                raise ValueError('Overlapping Hermes homes')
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
                self.profile_managers[key] = AgentProfiles(home, database, profiles=entry.get('office_profiles', []),
                                                           binding=key, preset=entry.get('profile_creation_preset'),
                                                           existing_homes=existing_homes)
        self.native = native
        self.skill_config = skill_config
        self.memory_native = None
        self.skill_history = None
        self.rule_native = None
        self.audit = sqlite3.connect(audit_file, timeout=5, isolation_level=None, check_same_thread=False)
        self.audit.execute('PRAGMA journal_mode=WAL')
        self.audit.execute('CREATE TABLE IF NOT EXISTS commands (key TEXT PRIMARY KEY, digest TEXT NOT NULL, actor TEXT NOT NULL, organization TEXT NOT NULL, agent TEXT NOT NULL, job TEXT NOT NULL, before_json TEXT NOT NULL, after_json TEXT, status TEXT NOT NULL, observed_at TEXT NOT NULL)')
        create_tables(self.audit)

    def profile_ids(self, key):
        manager = self.profile_managers.get(key)
        return manager.ids() if manager else sorted(self.legacy_profiles[key])

    def profile_reader(self, key, profile_id):
        root = self.bindings[key]
        if profile_id is None:
            return root
        if not isinstance(profile_id, str) or profile_id not in self.profile_ids(key):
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

    def snapshot(self, reader, empty_missing=False):
        try:
            jobs, updated_at = reader._read_store()
        except SourceError as exc:
            if not empty_missing or exc.code != 'source_not_found':
                raise
            return {'source': 'hermes-server', 'read_only': True, 'observed_at': datetime.now(timezone.utc).isoformat(),
                    'source_updated_at': None, 'timezone': reader.timezone, 'routines': [],
                    'capabilities': {'toggle': False, 'edit': False, 'run': False, 'create': True}}
        routines = []
        for job in jobs:
            item = reader._routine(job)
            terminal = job.get('state') in ('completed', 'cancelled')
            item.update(revision=revision(job), capabilities={'toggle': not terminal, 'edit': not terminal, 'run': False, 'remove': True})
            routines.append(item)
        return {'source': 'hermes-server', 'read_only': False, 'observed_at': datetime.now(timezone.utc).isoformat(),
                'source_updated_at': updated_at, 'timezone': reader.timezone, 'routines': routines,
                'capabilities': {'toggle': True, 'edit': True, 'run': False, 'create': True}}

    def request(self, operation, organization_id=None, agent_id=None, **kwargs):
        if operation == 'service_info':
            return {'service': 'control', 'protocol': CONTROL_PROTOCOL, 'operations': sorted(CONTROL_OPERATIONS)}
        reader = self.bindings.get((organization_id, agent_id))
        if reader is None:
            raise BrokerError('not_found', 404)
        if (organization_id, agent_id) in self.existing_profile_bindings:
            # These homes were mounted for profile editing. Keep the root cron
            # controls and do not expose other private data from the mounts.
            if operation not in ('profiles_list', 'profiles_patch', 'snapshot', 'mutate', 'routine_create', 'routine_remove'):
                raise BrokerError('not_found', 404)
            if kwargs.get('profile_id') not in (None, 'default') and operation != 'profiles_patch':
                raise BrokerError('not_found', 404)
        scoped = operation in ('snapshot', 'routine_runs', 'memory', 'memory_mutate', 'memory_add', 'memory_remove', 'processes', 'runtime', 'mutate',
                               'routine_create', 'routine_remove', 'routine_run', 'process_activation',
                               'learnings', 'learning_detail', 'learning_action', 'rules', 'rule_detail', 'rule_action')
        profile_id = kwargs.pop('profile_id', None) if scoped else None
        if operation == 'process_activation' and profile_id is None:
            raise BrokerError('invalid_change', 400)
        if scoped:
            reader = self.profile_reader((organization_id, agent_id), profile_id)
        empty_missing = profile_id not in (None, 'default')
        if operation == 'snapshot' and not kwargs:
            return self.snapshot(reader, empty_missing) | {'profile_id': profile_id or 'default'}
        if operation == 'routine_runs' and set(kwargs) == {'jobs'}:
            return self.routine_runs(reader, kwargs['jobs'], empty_missing)
        if operation == 'memory' and not kwargs:
            return self.memory_view(reader).snapshot(editable=True) | {'profile_id': profile_id or 'default'}
        if operation == 'memory_mutate':
            with self.profile_scope((organization_id, agent_id), profile_id):
                return self.mutate_memory(reader, organization_id, agent_id, kwargs, profile_id)
        if operation in ('memory_add', 'memory_remove'):
            with self.profile_scope((organization_id, agent_id), profile_id):
                return self.change_memory(operation, reader, organization_id, agent_id, kwargs, profile_id)
        if operation == 'processes' and not kwargs:
            return self.process_snapshot(reader, (organization_id, agent_id, profile_id or 'default'))
        if operation == 'process_activation':
            with self.profile_scope((organization_id, agent_id), profile_id), profile_config_lock(reader.home):
                return self.activate_process(reader, organization_id, agent_id, kwargs, profile_id)
        if operation in ('learnings', 'learning_detail', 'learning_action'):
            with self.profile_scope((organization_id, agent_id), profile_id):
                return self.learning(operation, reader, organization_id, agent_id, kwargs, profile_id)
        if operation in ('rules', 'rule_detail', 'rule_action'):
            return self.official_rule(operation, (organization_id, agent_id), kwargs, profile_id or 'default')
        if operation in ('routine_create', 'routine_remove', 'routine_run'):
            return self.change_routine(operation, reader, organization_id, agent_id, kwargs, profile_id, empty_missing)
        if operation.startswith('profiles_'):
            manager = self.profile_managers.get((organization_id, agent_id))
            if operation == 'profiles_integration_registry' and not kwargs:
                return dict(organization_id=organization_id, agent_id=agent_id,
                            profiles=self.profile_ids((organization_id, agent_id)))
            if operation == 'profiles_provider_registry' and not kwargs:
                return {'profiles': self.profile_ids((organization_id, agent_id))}
            if operation == 'profiles_run_model' and set(kwargs) == {'profile_id', 'native_run'}:
                # Private service-to-service data, like profiles_runtime.
                if not isinstance(kwargs['native_run'], str) or not RUN.fullmatch(kwargs['native_run']):
                    raise BrokerError('invalid_change', 400)
                return executed_model(self.profile_reader((organization_id, agent_id), kwargs['profile_id']).home,
                                      kwargs['native_run'])
            if manager is None:
                raise BrokerError('profiles_not_configured', 503)
            if operation == 'profiles_list' and not kwargs:
                return manager.list()
            if operation == 'profiles_runtime' and not kwargs:
                # Private service-to-service data; no public HTTP operation can select this verb.
                return {'profiles': [p['id'] for p in manager.summary()], 'api_keys': manager.private_keys()}
            if operation == 'profiles_create' and set(kwargs) == {'body', 'actor_id'}:
                created = manager.create(kwargs['body'], kwargs['actor_id'])
                return dict(manager.list(), created_profile_id=created['id'])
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
                if not empty_missing or exc.code != 'source_not_found':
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
                    'profile_id': profile_id or 'default',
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
            validate_change(change, MAX_STORED_PROMPT)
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
                return self.snapshot(reader, empty_missing) | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': True}}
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
                if set(effective).intersection({'enabled', 'name', 'schedule', 'prompt'}):
                    native.mutate(job_id, effective)
                result = self.snapshot(reader, empty_missing)
                after = next(r for r in result['routines'] if r['id'] == job_id)
                if 'enabled' in change and after['enabled'] != change['enabled']:
                    raise BrokerError('readback_failed')
                if 'name' in change and after['name'] != change['name'].strip():
                    raise BrokerError('readback_failed')
                if 'prompt' in change and not any(j['id'] == job_id and j.get('prompt') == change['prompt'].strip() for j in reader._read_store()[0]):
                    raise BrokerError('readback_failed')
                if 'schedule' in change and (after['schedule']['expression'] != change['schedule']['expression'].strip() or after['schedule']['timezone'] != change['schedule']['timezone']):
                    raise BrokerError('readback_failed')
                self.audit.execute('UPDATE commands SET after_json=?,status=? WHERE key=?',
                                   (json.dumps({k: after[k] for k in ('name', 'enabled', 'state', 'schedule', 'revision')}, sort_keys=True), 'done', change['idempotency_key']))
                return result | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': False}}
            except (ValueError, TypeError):
                raise BrokerError('invalid_change', 400) from None


    def _begin(self, key, digest, actor, organization_id, agent_id, target, before):
        """Return None for a new command, or the replay status of an identical one."""
        existing = self.audit.execute('SELECT digest,status FROM commands WHERE key=?', (key,)).fetchone()
        if existing:
            if existing[0] != digest:
                raise BrokerError('idempotency_conflict', 409)
            if existing[1] != 'done':
                raise BrokerError('pending_command', 409)
            return True
        self.audit.execute('INSERT INTO commands VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (key, digest, actor, organization_id, agent_id, target, json.dumps(before, sort_keys=True), None,
                            'pending', datetime.now(timezone.utc).isoformat()))
        return None

    def _finish(self, key, after, status='done'):
        self.audit.execute('UPDATE commands SET after_json=?,status=? WHERE key=?', (json.dumps(after, sort_keys=True), status, key))

    @staticmethod
    def _digest(*parts):
        return hashlib.sha256(json.dumps(list(parts), sort_keys=True).encode()).hexdigest()

    def routine_runs(self, reader, asked, empty_missing):
        """The current text and schedule of some routines, and what each one left after a given moment."""
        if (not isinstance(asked, dict) or not 1 <= len(asked) <= MAX_ROUTINES or
                any(not JOB_ID.fullmatch(job) or type(after) not in (int, float) for job, after in asked.items())):
            raise BrokerError('invalid_change', 400)
        try:
            stored = {job['id']: job for job in reader._read_store()[0]}
        except SourceError as exc:
            if not empty_missing or exc.code != 'source_not_found':
                raise
            stored = {}
        result, size = {}, 0
        for job_id, after in asked.items():
            job = stored.get(job_id)
            if job is None:
                result[job_id] = None
                continue
            item, prompt = reader._routine(job), job.get('prompt')
            busy, runs = runs_of(reader.home, job_id, after) if size < MAX_MESSAGE // 4 else (False, [])
            size += sum(len(run['text'].encode()) for run in runs)
            result[job_id] = {
                'name': item['name'], 'prompt': clean(prompt) if isinstance(prompt, str) else '', 'schedule': item['schedule'], 'enabled': item['enabled'],
                'next_run_at': item['next_run_at'], 'revision': revision(job), 'runs': runs,
                # Asked for now and not finished yet, or running on schedule.
                'busy': busy or bool(job.get('manual_run_at'))}
        return {'routines': result}

    def change_routine(self, operation, reader, organization_id, agent_id, kwargs, profile_id, empty_missing):
        create, run = operation == 'routine_create', operation == 'routine_run'
        try:
            if set(kwargs) != ({'actor_id', 'change'} if create else {'job_id', 'actor_id', 'change'}):
                raise ValueError('fields')
            actor = str(UUID(kwargs['actor_id']))
            change = validate_routine_create(kwargs['change'], MAX_STORED_PROMPT) if create else validate_routine_remove(kwargs['change'])
            if not create and (not isinstance(kwargs['job_id'], str) or not JOB_ID.fullmatch(kwargs['job_id'])):
                raise ValueError('id')
        except (ValueError, TypeError, AttributeError, KeyError):
            raise BrokerError('invalid_change', 400) from None
        job_id = None if create else kwargs['job_id']
        target = 'routine:create' if create else job_id
        digest = self._digest(operation, organization_id, agent_id, target, actor, change, profile_id)
        if not create and empty_missing and not (reader.home / 'cron' / 'jobs.json').exists():
            raise BrokerError('not_found', 404)
        if create:
            # Only processes installed and active in this same profile may be attached.
            active = {p['name'] for p in process_payload(reader.home)['processes'] if p['enabled'] is not False}
            if not set(change['skills']) <= active:
                raise BrokerError('process_unknown', 409)
        native = self.native or NativeCron()
        with self.profile_scope((organization_id, agent_id), profile_id), native.locked(reader.home):
            if self._begin(change['idempotency_key'], digest, actor, organization_id, agent_id, target,
                           {'operation': operation, 'job': job_id}):
                known = json.loads(self.audit.execute('SELECT after_json FROM commands WHERE key=?', (change['idempotency_key'],)).fetchone()[0])
                return self.snapshot(reader, True) | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': True,
                                                                  'routine_id': known.get('id')}}
            try:
                jobs = self.snapshot(reader, True)['routines']
                if create:
                    if len(jobs) >= MAX_ROUTINES:
                        raise BrokerError('invalid_change', 400)
                    try:
                        if hasattr(native, 'jobs'):
                            native.jobs.parse_schedule(change['schedule']['expression'])
                    except (ValueError, TypeError):
                        raise BrokerError('invalid_change', 400) from None
                    job_id = native.create(change)
                else:
                    before = next((j for j in jobs if j['id'] == job_id), None)
                    if before is None:
                        raise BrokerError('not_found', 404)
                    if before['revision'] != change['revision']:
                        raise BrokerError('stale_revision', 409)
                    if run and not before['enabled']:
                        # Hermes would turn it on to run it. Turning on is a decision of its own.
                        raise BrokerError('routine_off', 409)
                    (native.run if run else native.remove)(job_id)
            except BrokerError as exc:
                if exc.status in (400, 404, 409, 501):
                    self._finish(change['idempotency_key'], {'code': exc.code}, 'rejected')
                raise
            result = self.snapshot(reader, True)
            after = next((r for r in result['routines'] if r['id'] == job_id), None)
            if create:
                if (after is None or after['name'] != change['name'].strip() or
                        after['schedule']['expression'] != change['schedule']['expression'].strip() or
                        after['schedule']['timezone'] != change['schedule']['timezone']):
                    raise BrokerError('readback_failed')
                record = {'id': job_id, 'prompt_sha256': hashlib.sha256(change['prompt'].strip().encode()).hexdigest()}
            elif run:
                if after is None or not after['enabled']:
                    raise BrokerError('readback_failed')
                record = {'id': job_id, 'run': True}
            else:
                if after is not None:
                    raise BrokerError('readback_failed')
                record = {'id': job_id, 'removed': True}
            self._finish(change['idempotency_key'], record)
            return result | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': False, 'routine_id': job_id}}

    def process_snapshot(self, reader, scope, index=None):
        org, agent, profile = scope
        index = {} if index is None else index
        payload = process_payload(reader.home, controllable=True, index=index, scope=scope)
        official = official_skills(self.audit, scope)
        for item in payload['processes']:
            item['official'] = Path(index[item['id']][1]).name in official
            if item['official'] and item['enabled'] is not False and item['capabilities']['toggle']:
                item['capabilities']['toggle'] = False
                item['control_reason'] = 'É uma regra oficial da empresa. Para desativar, o dono precisa antes deixá-la de ser oficial.'
        return payload | {'organization_id': org, 'agent_id': agent, 'profile_id': profile}

    def activate_process(self, reader, organization_id, agent_id, kwargs, profile_id):
        try:
            if set(kwargs) != {'process_id', 'actor_id', 'change'} or not PROCESS_ID.fullmatch(kwargs['process_id']):
                raise ValueError('fields')
            actor = str(UUID(kwargs['actor_id']))
            change = validate_process_activation(kwargs['change'])
        except (ValueError, TypeError, AttributeError, KeyError):
            raise BrokerError('invalid_change', 400) from None
        process_id = kwargs['process_id']
        scope = (organization_id, agent_id, profile_id)
        digest = self._digest('process_activation', organization_id, agent_id, process_id, actor, change, profile_id)
        if self._begin(change['idempotency_key'], digest, actor, organization_id, agent_id, 'process:' + process_id,
                       {'revision': change['revision']}):
            return self.process_snapshot(reader, scope) | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': True}}
        try:
            index = {}
            current = self.process_snapshot(reader, scope, index)
            item = next((p for p in current['processes'] if p['id'] == process_id), None)
            if item is None:
                raise BrokerError('process_unknown', 404)
            if item['protected']:
                raise BrokerError('process_protected', 409)
            if item['official'] and item['capabilities']['toggle'] is not True:
                raise BrokerError('learning_official', 409)
            if item['capabilities']['toggle'] is not True or current['revision'] is None:
                raise BrokerError('process_config_unsupported', 409)
            if current['revision'] != change['revision']:
                raise BrokerError('stale_revision', 409)
            if item['enabled'] is not change['enabled']:
                native = self.skill_config or NativeSkillConfig(reader.home)
                if native.path != reader.home / 'config.yaml':
                    raise BrokerError('profile_unavailable', 503)
                config = native.read()
                from backend.agent_admin import skills_revision
                # The native reader must see the same skills section the panel was shown.
                if skills_revision(config.get('skills') or {}, scope) != change['revision']:
                    raise BrokerError('stale_revision', 409)
                name, identifier = index[process_id]
                native.write(toggled_skills(config, name, identifier, change['enabled']))
        except BrokerError as exc:
            if exc.status in (400, 404, 409, 501):
                self._finish(change['idempotency_key'], {'code': exc.code}, 'rejected')
            raise
        result = self.process_snapshot(reader, scope)
        after = next((p for p in result['processes'] if p['id'] == process_id), None)
        if after is None or after['enabled'] is not change['enabled']:
            raise BrokerError('readback_failed')
        self._finish(change['idempotency_key'], {'enabled': change['enabled'], 'revision': result['revision']})
        return result | {'command': {'id': change['idempotency_key'], 'status': 'applied', 'replayed': False}}

    def learning(self, operation, reader, organization_id, agent_id, kwargs, profile_id):
        native = self.skill_history = self.skill_history or NativeSkillHistory()
        scope = {'organization_id': organization_id, 'agent_id': agent_id, 'profile_id': profile_id or 'default'}

        def current():
            return Learnings(reader.home, native, official_skills(self.audit, tuple(scope.values())))

        def snapshot(view):
            return view.snapshot(people(self.audit, organization_id, agent_id)) | scope | {
                'observed_at': datetime.now(timezone.utc).isoformat()}
        if operation == 'learnings' and not kwargs:
            return snapshot(current())
        if operation == 'learning_detail' and set(kwargs) == {'learning_id'}:
            if not isinstance(kwargs['learning_id'], str) or not ENTRY_ID.fullmatch(kwargs['learning_id']):
                raise BrokerError('invalid_change', 400)
            return Learnings(reader.home, native).detail(kwargs['learning_id']) | scope
        try:
            if operation != 'learning_action' or set(kwargs) != {'actor_id', 'change'}:
                raise ValueError('fields')
            actor = str(UUID(kwargs['actor_id']))
            change = validate_learning_action(kwargs['change'])
        except (ValueError, TypeError, AttributeError, KeyError):
            raise BrokerError('invalid_change', 400) from None
        key, target = change['idempotency_key'], change.get('learning_id') or change['skill']
        digest = self._digest(operation, organization_id, agent_id, actor, change, profile_id or 'default')
        skill = skill_of(change, native.entries())
        with native.writing(skill):
            if self._begin(key, digest, actor, organization_id, agent_id, 'learning:' + target,
                           {'action': change['action'], 'skill': skill, 'profile': scope['profile_id']}):
                return snapshot(current()) | {'command': {'id': key, 'status': 'applied', 'replayed': True}}
            try:
                view, entry = current().apply(change)
            except BrokerError as exc:
                if exc.status in (400, 404, 409, 501):
                    self._finish(key, {'code': exc.code}, 'rejected')
                raise
            self._finish(key, {'entry': entry})
        return snapshot(view) | {'command': {'id': key, 'status': 'applied', 'replayed': False}}

    def official_rule(self, operation, agent, kwargs, profile_id):
        """A rule may be in several agents, so each step opens the scope of the one it touches, never one inside another."""
        native = self.rule_native = self.rule_native or NativeRules()
        key = (*agent, profile_id)
        scope = dict(zip(('organization_id', 'agent_id', 'profile_id'), key))

        @contextlib.contextmanager
        def rules(profile=profile_id, changing=None):
            home = self.profile_reader(agent, profile).home
            with self.profile_scope(agent, profile), native.writing(changing) if changing else contextlib.nullcontext():
                yield OfficialRules(home, native, self.audit, (*agent, profile))

        def snapshot():
            with rules() as here:
                result = here.snapshot()
            for other, skills in shared_with(self.audit, key).items():
                try:
                    with rules(other) as there:
                        found = {skill: there.installation(skill) for skill in skills}
                except (BrokerError, OSError):
                    found = {skill: {'profile_id': other, 'state': 'unavailable'} for skill in skills}
                for rule in result['rules']:
                    rule['agents'] += [found[rule['skill']]] if rule['skill'] in found else []
            return result | scope | {'available_agents': self.profile_ids(agent), 'observed_at': datetime.now(timezone.utc).isoformat()}
        if operation == 'rules' and not kwargs:
            return snapshot()
        if operation == 'rule_detail':
            number, suggestion = kwargs.get('version'), kwargs.get('suggestion')
            if (not {'skill'} <= set(kwargs) <= {'skill', 'version', 'suggestion'} or not isinstance(kwargs['skill'], str) or
                    not SKILL_NAME.fullmatch(kwargs['skill']) or not (number is None or type(number) is int and 1 <= number <= 100_000) or
                    not isinstance(suggestion, (str, type(None)))):
                raise BrokerError('invalid_change', 400)
            with rules() as here:
                return here.detail(kwargs['skill'], number, suggestion) | scope
        try:
            if operation != 'rule_action' or set(kwargs) != {'actor_id', 'change'}:
                raise ValueError('fields')
            actor = str(UUID(kwargs['actor_id']))
            change = validate_rule_action(kwargs['change'])
        except (ValueError, TypeError, AttributeError, KeyError):
            raise BrokerError('invalid_change', 400) from None
        command, digest = change['idempotency_key'], self._digest(operation, *key, actor, change)
        done = {'command': {'id': command, 'status': 'applied', 'replayed': True}}
        if self.audit.execute("SELECT 1 FROM commands WHERE key=? AND digest=? AND status='done'", (command, digest)).fetchone():
            return snapshot() | done  # A dismissed suggestion no longer says which Skill it was about.
        with rules() as here:
            skill = skill_of_rule(change, here)
        if self._begin(command, digest, actor, *agent, 'rule:' + skill,
                       {'action': change['action'], 'version': change.get('version'), 'profile': profile_id, 'target': change.get('profile')}):
            return snapshot() | done
        try:
            entries = self.change_rule(rules, key, skill, change, actor)
        except BrokerError as exc:
            if exc.status in (400, 404, 409, 501):
                self._finish(command, {'code': exc.code}, 'rejected')
            raise
        self._finish(command, {'entries': [entry for entry in entries if entry]})
        return snapshot() | {'command': {'id': command, 'status': 'applied', 'replayed': False}}

    def change_rule(self, rules, key, skill, change, actor):
        action, target = change['action'], change.get('profile')
        others = [other for other, skills in shared_with(self.audit, key).items() if skill in skills]
        if action in ('share', 'unshare', 'retire'):
            with rules() as here:
                rule = here.rule(skill)
            if rule is None or rule['version'] != change['version']:
                raise BrokerError('rule_stale', 409)
            if target == (key[2] if action == 'share' else rule['origin']):
                raise BrokerError('invalid_change' if action == 'share' else 'rule_origin', 409)
            if action == 'share':
                with rules(target, skill) as there:
                    return [there.receive(rule)]
            for other in others if action == 'retire' else [target]:
                with rules(other, skill) as there:
                    there.leave(rule, archive=action == 'unshare')
            if action == 'unshare':
                return []
        with rules(changing=skill) as here:
            entries = [here.apply(change, actor)]
        if action in ('approve', 'publish', 'restore'):
            for other in others:
                # The new version is already approved. An agent that cannot take it now shows as left behind.
                with contextlib.suppress(BrokerError, OSError), rules(other, skill) as there:
                    entries.append(there.update(skill))
        return entries

    def memory_view(self, reader):
        if self.memory_native is None:
            # Probed once per broker process; the import is only possible in Hermes' own interpreter.
            self.memory_native = native_memory_capabilities()
        return MemoryView(reader.home, capabilities=self.memory_native)

    def _command(self, key, digest, actor, organization_id, agent_id, target, before, view, apply):
        """Idempotent private audit around one native memory command. Never stores memory text."""
        existing = self.audit.execute('SELECT digest,status FROM commands WHERE key=?', (key,)).fetchone()
        if existing:
            if existing[0] != digest:
                raise BrokerError('idempotency_conflict', 409)
            if existing[1] != 'done':
                raise BrokerError('pending_command', 409)
            return view.snapshot(editable=True) | {'command': {'id': key, 'status': 'applied', 'replayed': True}}
        self.audit.execute('INSERT INTO commands VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (key, digest, actor, organization_id, agent_id, target, json.dumps(before), None, 'pending',
                            datetime.now(timezone.utc).isoformat()))
        try:
            result, after = apply()
        except MemoryError as exc:
            # A definite refusal is recorded; unknown native failures stay pending for review.
            if getattr(exc, 'status', 503) in (400, 409, 501):
                self.audit.execute('UPDATE commands SET after_json=?,status=? WHERE key=?',
                                   (json.dumps({'code': exc.code}), 'rejected', key))
            raise
        self.audit.execute('UPDATE commands SET after_json=?,status=? WHERE key=?', (json.dumps(after), 'done', key))
        return result | {'command': {'id': key, 'status': 'applied', 'replayed': False}}

    def change_memory(self, operation, reader, organization_id, agent_id, kwargs, profile_id=None):
        add = operation == 'memory_add'
        expected = {'actor_id', 'change'} if add else {'node_id', 'actor_id', 'change'}
        if set(kwargs) != expected:
            raise BrokerError('invalid_change', 400)
        change = kwargs['change']
        try:
            actor = str(UUID(kwargs['actor_id']))
            if add:
                if (not isinstance(change, dict) or set(change) != {'section', 'text', 'idempotency_key'} or
                        change['section'] not in MEMORY_SECTIONS or not isinstance(change['text'], str) or
                        not 1 <= len(change['text']) <= 12000):
                    raise ValueError('change')
            elif (not isinstance(change, dict) or set(change) != {'revision', 'idempotency_key'} or
                  not isinstance(kwargs['node_id'], str) or not NODE_ID.fullmatch(kwargs['node_id']) or
                  change['revision'] != kwargs['node_id']):
                raise ValueError('change')
            if str(UUID(change['idempotency_key'])) != change['idempotency_key']:
                raise ValueError('key')
        except (ValueError, TypeError, AttributeError, KeyError):
            raise BrokerError('invalid_change', 400) from None
        target = 'memory:add:' + change['section'] if add else kwargs['node_id']
        digest = hashlib.sha256(json.dumps([operation, organization_id, agent_id, target, actor, change] +
                                           ([profile_id] if profile_id is not None else []), sort_keys=True).encode()).hexdigest()
        view = self.memory_view(reader)
        if add:
            text_hash = hashlib.sha256(change['text'].strip().encode()).hexdigest()
            return self._command(change['idempotency_key'], digest, actor, organization_id, agent_id, target,
                                 {'section': change['section']}, view,
                                 lambda: (view.add(change['section'], change['text']), {'content_sha256': text_hash}))
        return self._command(change['idempotency_key'], digest, actor, organization_id, agent_id, target,
                             {'revision': kwargs['node_id']}, view,
                             lambda: (view.remove(kwargs['node_id'], change['revision']), {'removed': True}))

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
        view = self.memory_view(reader)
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


LAST_ANSWERS = 11  # Seconds, for all the addresses of a service together. `docker stop` waits 15 s.


class SideServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


def turns(broker, server_class):
    """How a service takes turns: one request at a time, as always.

    A service may name `side_operations`, which wait for another service. Those take turns only among
    themselves, so who asked for something slow does not make everybody else wait. Its `free_operations`
    take no turn: the service itself makes them safe to run together.
    """
    side, free = (getattr(broker, name, None) for name in ('side_operations', 'free_operations'))
    side, free = (names if isinstance(names, frozenset) else frozenset() for names in (side, free))
    if not side | free:
        return server_class, lambda _operation: contextlib.nullcontext()
    main, aside = threading.Lock(), threading.Lock()
    return SideServer, lambda operation: contextlib.nullcontext() if operation in free else aside if operation in side else main


@contextlib.contextmanager
def broker_listener(broker, socket_path, peer_uid, *, whatsapp_relay=False):
    if whatsapp_relay and not hasattr(socket, 'SO_PEERCRED'):
        raise ValueError('Dedicated WhatsApp relay requires Unix peer credentials')
    server_class, turn = turns(broker, socketserver.UnixStreamServer)
    working = set()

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
                if (body.get('context') == WHATSAPP_PRIVATE) != whatsapp_relay:
                    raise BrokerError('integration_access_denied', 403)
                large_operations = ('office_work_create', 'office_work_update', 'office_work_blocks_patch',
                                    'office_work_workspace_pages_create', 'office_work_workspace_pages_update',
                                    'office_work_workspace_databases_create', 'office_work_workspace_databases_update',
                                    'office_work_workspace_databases_record_create', 'office_work_workspace_databases_record_update',
                                    'office_work_workspace_databases_view_create', 'office_work_workspace_databases_view_update',
                                    'rule_action', 'office_channel_post', 'workspace_tool', 'connected_action', *ROUTINE_TEXT)
                if len(raw) > 16384 and body.get('operation') not in large_operations:
                    raise BrokerError('invalid_change', 400)
                working.add(threading.current_thread())
                with turn(body.get('operation')):
                    result = {'data': broker.request(**body)}
            except SourceError as exc:
                result = {'error': {'code': exc.code, 'status': getattr(exc, 'status', 503)}}
            except Exception:
                result = {'error': {'code': 'broker_unavailable', 'status': 503}}
            encoded = json.dumps(result, separators=(',', ':'), ensure_ascii=False).encode()
            if len(encoded) > MAX_MESSAGE - 1:
                encoded = b'{"error":{"code":"response_too_large","status":503}}'
            self.wfile.write(encoded + b'\n')

        def finish(self):
            working.discard(threading.current_thread())
            super().finish()

    path = Path(socket_path)
    if path.exists():
        if not path.is_socket():
            raise ValueError('Socket path occupied')
        path.unlink()
    with server_class(str(path), Handler) as server:
        path.chmod(0o660)
        mine, end = path.stat().st_ino, []

        def leave():
            """Nobody else gets in. An address that stays behind looks like a service that is ready."""
            if not end:
                end.append(time.monotonic() + LAST_ANSWERS)
                with contextlib.suppress(OSError):
                    if path.stat().st_ino == mine:
                        path.unlink()
                server.server_close()
        server.leave = leave
        try:
            yield server
        finally:
            leave()
            for thread in working - {threading.current_thread()}:  # What was being done gets to answer.
                thread.join(max(0, end[0] - time.monotonic()))


def stop_when_asked(server):
    """Ends the service when the system asks. The first process of a container ignores the request unless it answers it."""
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())


def serve(broker, socket_path, peer_uid, *, container=False):
    with broker_listener(broker, socket_path, peer_uid) as server:
        if container:
            stop_when_asked(server)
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
    broker = ControlBroker(entries, args.audit)
    registry = None
    if path := os.environ.get('DOERS_INTEGRATION_REGISTRY_SOCKET'):
        from backend.integration_profile_registry import start_registry
        if len(entries) != 1:
            raise ValueError('A private profile registry requires exactly one binding')
        peers = {int(uid) for uid in os.environ['DOERS_INTEGRATION_REGISTRY_UIDS'].split(',')}
        registry = start_registry(path, broker, next(iter(broker.bindings)), peers)
    try:
        serve(broker, args.socket, args.peer_uid)
    finally:
        if registry:
            registry.shutdown()
            registry.server_close()

if __name__ == '__main__':
    main()
