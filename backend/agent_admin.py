"""Agent administration commands executed inside the private control broker.

Routine creation/removal and process (skill) activation. Every command is bound to a
server-allowlisted Hermes home, idempotent, revision-checked and confirmed by readback.
Native Hermes helpers are injected so tests never import or touch a real runtime.
"""
import copy
import hashlib
import inspect
import json
import re
from pathlib import Path
from uuid import UUID

from backend.operations import BrokerError, validate_schedule
from backend.memory_view import SECRET

MAX_PROMPT = 8000
# What is stored may also carry the line that tells a routine where to leave files for its channel.
MAX_STORED_PROMPT = MAX_PROMPT + 1000
MAX_ROUTINES = 100
MAX_ROUTINE_SKILLS = 10
# Behavior the platform installs on every profile; never switchable from the panel.
PROTECTED_PROCESSES = frozenset(('hermes-agent', 'i-have-adhd'))
PROCESS_ID = re.compile(r'[a-f0-9]{24}\Z')
REVISION = re.compile(r'[a-f0-9]{64}\Z')


def _key(body):
    if not isinstance(body.get('idempotency_key'), str) or str(UUID(body['idempotency_key'])) != body['idempotency_key']:
        raise ValueError('idempotency_required')


def _plain(value, maximum, multiline=False):
    if (not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum or '\x00' in value or
            any(ord(c) < 32 and not (multiline and c in '\n\r\t') for c in value)):
        raise ValueError('invalid_text')
    return value.strip()


def validate_prompt(value, limit=MAX_PROMPT):
    # A routine prompt is stored in plain text and re-sent on every run.
    if SECRET.search(_plain(value, limit, multiline=True)):
        raise ValueError('sensitive_prompt')


def validate_routine_create(body, limit=MAX_PROMPT):
    if not isinstance(body, dict) or set(body) != {'name', 'prompt', 'schedule', 'skills', 'idempotency_key'}:
        raise ValueError('invalid_fields')
    _key(body)
    _plain(body['name'], 160)
    validate_prompt(body['prompt'], limit)
    validate_schedule(body['schedule'])
    skills = body['skills']
    if (not isinstance(skills, list) or len(skills) > MAX_ROUTINE_SKILLS or len(set(skills)) != len(skills) or
            any(not isinstance(s, str) or not 1 <= len(s) <= 160 for s in skills)):
        raise ValueError('invalid_skills')
    return body


def validate_routine_remove(body):
    if not isinstance(body, dict) or set(body) != {'revision', 'idempotency_key'}:
        raise ValueError('invalid_fields')
    if not isinstance(body['revision'], str) or not REVISION.fullmatch(body['revision']):
        raise ValueError('revision_required')
    _key(body)
    return body


def validate_process_activation(body):
    if not isinstance(body, dict) or set(body) != {'enabled', 'revision', 'idempotency_key'}:
        raise ValueError('invalid_fields')
    if type(body['enabled']) is not bool or not isinstance(body['revision'], str) or not REVISION.fullmatch(body['revision']):
        raise ValueError('invalid_change')
    _key(body)
    return body


def skills_revision(skills, scope=None):
    section = skills if isinstance(skills, dict) else {}
    return hashlib.sha256(json.dumps([scope, section] if scope else section, sort_keys=True,
                                     separators=(',', ':'), ensure_ascii=False, default=str).encode()).hexdigest()


def native_cron_create(jobs, spec):
    """Create through Hermes' own job store. Refuse instead of guessing an unknown signature."""
    create = getattr(jobs, 'create_job', None)
    if not callable(create):
        raise BrokerError('routine_unsupported', 501)
    params = inspect.signature(create).parameters
    if not {'prompt', 'schedule', 'name', 'deliver'} <= set(params):
        raise BrokerError('routine_unsupported', 501)
    kwargs = dict(prompt=spec['prompt'].strip(), schedule=spec['schedule']['expression'].strip(),
                  name=spec['name'].strip(), deliver='local')
    if spec['skills']:
        if 'skills' not in params:
            raise BrokerError('routine_unsupported', 501)
        kwargs['skills'] = list(spec['skills'])
    job = create(**kwargs)
    job_id = job.get('id') if isinstance(job, dict) else job
    if not isinstance(job_id, str) or not job_id:
        raise BrokerError('readback_failed')
    # Same native path the panel already uses for schedule edits: parsed schedule + timezone.
    jobs.update_job(job_id, {'schedule': jobs.parse_schedule(spec['schedule']['expression'].strip()),
                             'timezone': spec['schedule']['timezone']})
    return job_id


def native_cron_run(jobs, job_id):
    """Hermes runs it at its next check, about a minute at most, and keeps the usual schedule."""
    trigger = getattr(jobs, 'trigger_job', None)
    if not callable(trigger):
        raise BrokerError('routine_unsupported', 501)
    if not trigger(job_id):
        raise BrokerError('not_found', 404)


def native_cron_remove(jobs, job_id):
    remove = getattr(jobs, 'remove_job', None)
    if not callable(remove):
        raise BrokerError('routine_unsupported', 501)
    if remove(job_id) is False:
        raise BrokerError('not_found', 404)


class NativeSkillConfig:
    """Hermes' own config reader/atomic writer; must run inside the profile scope."""
    def __init__(self, home):
        self.path = home / 'config.yaml'

    def check_path(self):
        from hermes_cli.config import get_config_path
        if Path(get_config_path()) != self.path or self.path.resolve() != self.path or not self.path.is_file():
            raise BrokerError('profile_unavailable', 503)

    def read(self):
        from hermes_cli.config import read_raw_config_readonly
        self.check_path()
        result = read_raw_config_readonly()
        if not isinstance(result, dict):
            raise BrokerError('process_config_unsupported', 503)
        return result

    def write(self, config):
        from hermes_cli.config import atomic_config_replace
        self.check_path()
        atomic_config_replace(self.path, config)


def toggled_skills(config, name, identifier, enabled):
    """Return a config copy changing only skills.disabled for one process."""
    candidate = copy.deepcopy(config)
    skills = candidate.get('skills')
    if skills is None:
        skills = candidate['skills'] = {}
    if not isinstance(skills, dict):
        raise BrokerError('process_config_unsupported', 409)
    values = skills.get('disabled') or []
    values = [values] if isinstance(values, str) else values
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise BrokerError('process_config_unsupported', 409)
    if enabled:
        values = [v for v in values if v not in (name, identifier)]
    elif name not in values and identifier not in values:
        values = values + [name]
    skills['disabled'] = values
    return candidate
