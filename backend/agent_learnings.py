"""What an agent changed in its own Skills, and the one native step back for each of them.

Hermes already records every Skill mutation with its before and after content and knows how to undo,
archive and restore. This module only reads that record, explains it in plain terms and asks Hermes
to act. It never edits a Skill itself, and must run inside the profile scope.
"""
import contextlib
import difflib
import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

from backend.agent_admin import PROTECTED_PROCESSES
from backend.operations import BrokerError
from backend.processes import clean, safe_bytes

ENTRY_ID = re.compile(r'[a-f0-9]{12}\Z')
SKILL_NAME = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}\Z')
ARCHIVE_STAMP = re.compile(r'-\d{14}\Z')
ACTIONS = ('undo', 'redo', 'recover', 'archive', 'restore')
MAX_ROWS = 200
MAX_FILE = 256 * 1024
MAX_FILES = 12
MAX_LINES = 400
MAX_TEXT = 120_000
KINDS = {'create': 'created', 'edit': 'edited', 'patch': 'edited', 'write_file': 'edited', 'remove_file': 'edited',
         'delete': 'removed', 'archive': 'archived', 'restore': 'restored', 'rollback': 'undone'}


def validate_learning_action(body):
    if not isinstance(body, dict) or body.get('action') not in ACTIONS:
        raise ValueError('invalid_action')
    target = 'skill' if body['action'] == 'restore' else 'learning_id'
    pattern = SKILL_NAME if target == 'skill' else ENTRY_ID
    if (set(body) != {'action', target, 'idempotency_key'} or not isinstance(body[target], str) or
            not pattern.fullmatch(body[target]) or not isinstance(body['idempotency_key'], str) or
            str(UUID(body['idempotency_key'])) != body['idempotency_key']):
        raise ValueError('invalid_fields')
    return body


class NativeSkillHistory:
    """The only place that touches Hermes' Skill history. `native_admin_smoke` checks it on a real install."""
    def __init__(self):
        try:
            from tools import skill_ledger, skill_usage
            from tools.skill_manager_tool import _skill_mutation_lock
            for module, names in ((skill_ledger, ('list_entries', 'read_blob', 'rollback_entry', 'ledger_enabled',
                                                  'set_ledger_actor', 'reset_ledger_actor')),
                                  (skill_usage, ('archive_skill', 'restore_skill', 'is_locked', 'get_record',
                                                 'list_archived_skill_names'))):
                if not all(callable(getattr(module, name, None)) for name in names):
                    raise ImportError('Unknown Skill history')
        except (ImportError, AttributeError):
            raise BrokerError('learning_unsupported', 501) from None
        self.ledger, self.usage, self.lock = skill_ledger, skill_usage, _skill_mutation_lock

    def recording(self):
        return bool(self.ledger.ledger_enabled())

    def entries(self):
        return self.ledger.list_entries()

    def blob(self, digest):
        return self.ledger.read_blob(digest)

    def archived(self):
        return self.usage.list_archived_skill_names()

    def locked(self, skill):
        try:
            return bool(self.usage.is_locked(skill))
        except Exception:
            return True  # An unreadable lock is a lock.

    def pinned(self, skill):
        return bool(self.usage.get_record(skill).get('pinned'))

    @contextlib.contextmanager
    def writing(self, skill):
        """Hermes' own per-Skill lock, so the agent cannot edit in the middle, recorded as a person's act."""
        with self.lock(skill):
            token = self.ledger.set_ledger_actor('user')
            try:
                yield
            finally:
                self.ledger.reset_ledger_actor(token)

    def rollback(self, entry_id):
        return self.ledger.rollback_entry(entry_id)

    def archive(self, skill):
        return self.usage.archive_skill(skill)

    def restore(self, skill):
        return self.usage.restore_skill(skill)


def _files(entry, side):
    rows = entry.get(side)
    return {str(i['path']): str(i['sha256']) for i in rows if isinstance(i, dict) and i.get('path') and i.get('sha256')} \
        if isinstance(rows, list) else {}


def _skill(entry):
    return Path(str(entry.get('skill') or '')).name


def _digest(home, path):
    try:
        return hashlib.sha256(safe_bytes(home, path, 2 * 1024 * 1024)).hexdigest()
    except (OSError, ValueError):
        return None


class Learnings:
    def __init__(self, home, native):
        self.home, self.native = Path(home), native
        # Internal safety copies are part of an undo, not a change of their own.
        self.rows = [r for r in native.entries() if ENTRY_ID.fullmatch(str(r.get('id'))) and r.get('action') != 'pre-rollback']
        self.by_id = {r['id']: r for r in self.rows}
        self.latest = {}
        for row in self.rows:  # Newest first.
            self.latest.setdefault(_skill(row), row['id'])
        self._blobs = {}

    def _has_blob(self, digest):
        if digest not in self._blobs:
            self._blobs[digest] = bool(re.fullmatch(r'[a-f0-9]{64}', digest)) and self.native.blob(digest) is not None
        return self._blobs[digest]

    def available(self, row):
        """False for changes recorded in another home, or whose content Hermes no longer keeps."""
        files = [(path, digest) for side in ('before', 'after') for path, digest in _files(row, side).items()]
        return bool(files) and all(Path(path).is_relative_to(self.home) and '..' not in Path(path).parts and
                                   self._has_blob(digest) for path, digest in files)

    @staticmethod
    def origin(row):
        evidence = row.get('evidence') if isinstance(row.get('evidence'), dict) else {}
        if row.get('actor') == 'user':
            return 'person'
        # Hermes calls both the review after a conversation and its own maintenance "curator".
        if row.get('actor') == 'curator':
            return 'review' if evidence.get('session_id') else 'maintenance'
        return 'conversation'

    def kind(self, row):
        kind = KINDS.get(row.get('action'))
        if kind == 'undone':
            target = self.by_id.get((row.get('evidence') or {}).get('rollback_target'))
            if target is not None and target.get('action') == 'rollback' and self.kind(target) == 'undone':
                return 'redone'
        return kind

    def untouched(self, row):
        """The files are still exactly as this change left them."""
        before, after = _files(row, 'before'), _files(row, 'after')
        return (all(_digest(self.home, path) == digest for path, digest in after.items()) and
                not any(Path(path).exists() for path in before.keys() - after.keys()))

    def step(self, row):
        """(action, reason) for the newest change of a Skill; older ones only show their content."""
        skill, kind = _skill(row), self.kind(row)
        if self.latest.get(skill) != row['id']:
            return None, 'older'
        action = {'created': 'archive', 'restored': 'archive', 'edited': 'undo', 'redone': 'undo',
                  'undone': 'redo', 'removed': 'recover'}.get(kind)
        if action is None or skill in self.archived_names():
            return None, 'archived'
        if skill in PROTECTED_PROCESSES or not SKILL_NAME.fullmatch(skill):
            return None, 'protected'
        if self.native.locked(skill):
            return None, 'locked'
        if action == 'archive' and self.native.pinned(skill):
            return None, 'protected'
        if not self.untouched(row):
            return None, 'changed'
        return action, None

    def archived_names(self):
        if not hasattr(self, '_archived'):
            self._archived = {ARCHIVE_STAMP.sub('', name) for name in self.native.archived()}
        return self._archived

    def snapshot(self, people=None):
        listed, unavailable = [], 0
        for row in self.rows:
            kind, origin = self.kind(row), self.origin(row)
            if kind is None:
                continue
            if not self.available(row):
                unavailable += 1
                continue
            if origin == 'maintenance' and kind in ('archived', 'restored'):
                continue
            listed.append((row, kind, origin))
        items = []
        for row, kind, origin in listed[:MAX_ROWS]:
            action, reason = self.step(row)
            items.append(dict(id=row['id'], at=str(row.get('ts') or '')[:40], skill=clean(_skill(row))[:64], kind=kind,
                              origin=origin, files=len(_files(row, 'before').keys() | _files(row, 'after').keys()),
                              action=action, reason=reason, actor=(people or {}).get(row['id']),
                              capabilities={'act': action is not None}))
        archived = [dict(skill=name, capabilities={'act': True}) for name in sorted(self.archived_names())
                    if SKILL_NAME.fullmatch(name)]
        return dict(source='hermes-server', learnings=items, total=len(listed), unavailable=unavailable,
                    archived=archived, recording=self.native.recording(), applies_to='future_sessions',
                    capabilities={'act': True})

    def detail(self, entry_id):
        row = self.by_id.get(entry_id)
        if row is None or self.kind(row) is None or not self.available(row):
            raise BrokerError('not_found', 404)
        before, after = _files(row, 'before'), _files(row, 'after')
        paths, files = sorted(before.keys() | after.keys(), key=lambda p: (Path(p).name != 'SKILL.md', p)), []
        room, text = MAX_LINES, MAX_TEXT
        for path in paths[:MAX_FILES]:
            lines, cut = self._diff(before.get(path), after.get(path)), False
            if lines is not None:
                kept = []
                for line in lines[:room]:
                    if (text := text - len(line[1])) < 0:
                        break
                    kept.append(line)
                room, cut, lines = room - len(kept), len(kept) < len(lines), kept
            files.append(dict(name=self._name(path, _skill(row)), readable=lines is not None, lines=lines or [], truncated=cut,
                              state='added' if path not in before else 'removed' if path not in after else 'changed'))
        return dict(source='hermes-server', learning_id=entry_id, files=files, omitted=max(0, len(paths) - MAX_FILES))

    @staticmethod
    def _name(path, skill):
        parts = Path(path).parts
        inside = parts[len(parts) - 1 - parts[::-1].index(skill) + 1:] if skill in parts[:-1] else parts[-1:]
        return clean('/'.join(inside))[:180]

    def _text(self, digest):
        if digest is None:
            return []
        raw = self.native.blob(digest)
        if raw is None or len(raw) > MAX_FILE or b'\x00' in raw:
            raise ValueError('Not readable')
        return clean(raw.decode('utf-8')).splitlines()

    def _diff(self, before, after):
        """Line changes with two lines of context. Credential-looking lines were already hidden."""
        try:
            old, new = self._text(before), self._text(after)
        except (ValueError, UnicodeDecodeError):
            return None
        lines = []
        for group in difflib.SequenceMatcher(None, old, new, autojunk=len(old) + len(new) > 4000).get_grouped_opcodes(2):
            if lines:
                lines.append(['gap', ''])
            for tag, a, b, c, d in group:
                if tag == 'equal':
                    lines += [['same', line] for line in old[a:b]]
                    continue
                lines += [['removed', line] for line in old[a:b]] + [['added', line] for line in new[c:d]]
        return lines

    def apply(self, change):
        """Run one native step and return the id Hermes gave it. The caller holds `native.writing`."""
        action = change['action']
        if action == 'restore':
            skill, row = change['skill'], None
            if skill not in self.archived_names():
                raise BrokerError('learning_stale', 409)
        else:
            row = self.by_id.get(change['learning_id'])
            if row is None or not self.available(row):
                raise BrokerError('not_found', 404)
            skill = _skill(row)
            allowed, reason = self.step(row)
            if allowed != action:
                raise BrokerError('learning_locked' if reason in ('locked', 'protected') else 'learning_stale', 409)
        if action in ('archive', 'restore'):
            done, _ = getattr(self.native, action)(skill)
        else:
            done, _ = self.native.rollback(row['id'])
        if not done:
            raise BrokerError('learning_rejected', 409)
        after = Learnings(self.home, self.native)
        if action in ('archive', 'restore'):
            confirmed = (skill in after.archived_names()) is (action == 'archive')
        else:
            wanted, left = _files(row, 'before'), _files(row, 'after')
            confirmed = (all(_digest(self.home, path) == digest for path, digest in wanted.items()) and
                         not any(Path(path).exists() for path in left.keys() - wanted.keys()))
        if not confirmed:
            raise BrokerError('readback_failed')
        newest = after.latest.get(skill)
        return after, newest if newest not in self.by_id else None


def skill_of(change, rows):
    """The Skill whose native lock must be held before the change is checked again."""
    if change['action'] == 'restore':
        return change['skill']
    row = next((r for r in rows if r.get('id') == change['learning_id']), None)
    if row is None or not SKILL_NAME.fullmatch(_skill(row)):
        raise BrokerError('not_found', 404)
    return _skill(row)


def people(audit, organization_id, agent_id):
    """Who asked for each step taken from the panel, by the id Hermes gave it."""
    rows = audit.execute("SELECT actor, after_json FROM commands WHERE organization=? AND agent=? AND status='done' "
                         "AND job LIKE 'learning:%'", (organization_id, agent_id)).fetchall()
    return {entry: actor for actor, after in rows if (entry := json.loads(after or '{}').get('entry'))}
