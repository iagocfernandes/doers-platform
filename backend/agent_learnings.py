"""What an agent changed in its own Skills, and the one native step back for each of them.

Hermes already records every Skill mutation with its before and after content and knows how to undo,
archive and restore. This module only reads that record, explains it in plain terms and asks Hermes
to act. It never edits a Skill itself, and must run inside the profile scope.
"""
import contextlib
import difflib
import fcntl
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from uuid import UUID

from backend.agent_admin import PROTECTED_PROCESSES
from backend.operations import BrokerError
from backend.processes import clean, clean_document, safe_bytes

ENTRY_ID = re.compile(r'[a-f0-9]{12}\Z')
SKILL_NAME = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}\Z')
ARCHIVE_STAMP = re.compile(r'-\d{14}\Z')
ACTIONS = ('undo', 'redo', 'recover', 'archive', 'restore')
MAX_ROWS = 200
MAX_HASHED = 32 * 1024 * 1024
LOCK_SECONDS = 5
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


SUPPORT_DIRS = frozenset(('references', 'templates', 'assets', 'scripts'))


class NativeSkillHistory:
    """The only place that touches Hermes' Skill history. `native_admin_smoke` checks it on a real install."""
    def __init__(self):
        try:
            from agent.skill_utils import iter_skill_index_files
            from tools import skill_ledger, skill_usage
            from tools.skill_lock import is_locked_skill
            from tools.skill_manager_tool import _skill_lock_path, _skill_mutation_lock
            for module, names in ((skill_ledger, ('list_entries', 'read_blob', 'rollback_entry', 'ledger_enabled',
                                                  'set_ledger_actor', 'reset_ledger_actor')),
                                  (skill_usage, ('archive_skill', 'restore_skill', 'get_record', 'read_skill_name', 'is_locked',
                                                 'list_archived_skill_names'))):
                if not all(callable(getattr(module, name, None)) for name in names):
                    raise ImportError('Unknown Skill history')
        except (ImportError, AttributeError):
            raise BrokerError('learning_unsupported', 501) from None
        self.ledger, self.usage, self.lock, self.lock_path = skill_ledger, skill_usage, _skill_mutation_lock, _skill_lock_path
        self.is_locked, self.skill_files = is_locked_skill, iter_skill_index_files

    def recording(self):
        return bool(self.ledger.ledger_enabled())

    def entries(self):
        return self.ledger.list_entries()

    def blob(self, digest):
        return self.ledger.read_blob(digest)

    def archived(self):
        """Folder names in the archive; a second copy of the same Skill carries a timestamp."""
        return self.usage.list_archived_skill_names()

    def active(self, home):
        """(name, folder) of every Skill in use. The name inside the file may differ from the folder."""
        return [(self.usage.read_skill_name(path, fallback=path.parent.name), path.parent)
                for path in self.skill_files(home / 'skills', 'SKILL.md')]

    def locked(self, skill):
        try:
            # The first raises when the record is corrupt; the second also knows the folder name.
            return bool(self.usage.is_locked(skill) or self.is_locked(skill))
        except Exception:
            return True  # An unreadable lock is a lock.

    def pinned(self, skill):
        return bool(self.usage.get_record(skill).get('pinned'))

    @contextlib.contextmanager
    def writing(self, skill):
        """Hermes' own per-Skill lock, so the agent cannot edit in the middle, recorded as a person's act."""
        self._wait(skill)
        with self.lock(skill):
            token = self.ledger.set_ledger_actor('user')
            try:
                yield
            finally:
                self.ledger.reset_ledger_actor(token)

    def _wait(self, skill):
        """The native lock waits forever, and this service answers one request at a time."""
        path, deadline = Path(self.lock_path(skill)), time.monotonic() + LOCK_SECONDS
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'a+') as stream:
            while True:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        raise BrokerError('learning_busy', 409) from None
                    time.sleep(0.05)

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
        return hashlib.sha256(safe_bytes(home, path, MAX_HASHED)).hexdigest()
    except (OSError, ValueError):
        return None


def readable(raw):
    """Filtered lines of one stored file, or ValueError when it is not text the panel can show."""
    if raw is None or len(raw) > MAX_FILE or b'\x00' in raw:
        raise ValueError('Not readable')
    return clean_document(raw.decode('utf-8')).splitlines()


def diff_lines(old, new):
    """Line changes with two lines of context."""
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


class Learnings:
    def __init__(self, home, native, official=frozenset()):
        self.home, self.native, self.official = Path(home), native, official
        # Internal safety copies are part of an undo, not a change of their own.
        self.rows = [r for r in native.entries() if ENTRY_ID.fullmatch(str(r.get('id'))) and r.get('action') != 'pre-rollback']
        self.by_id = {r['id']: r for r in self.rows}
        self.latest = {}
        for row in self.rows:  # Newest first.
            self.latest.setdefault(_skill(row), row['id'])
        self.kinds = {}
        for row in reversed(self.rows):  # A rollback names an older entry, whose kind is already known.
            self.kinds[row['id']] = self._kind(row)
        self._blobs = {}
        self.active = native.active(self.home)
        self.copies = Counter(ARCHIVE_STAMP.sub('', name) for name in native.archived())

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
        return self.kinds[row['id']]

    def _kind(self, row):
        kind = KINDS.get(row.get('action'))
        if kind == 'undone':
            target = self.by_id.get((row.get('evidence') or {}).get('rollback_target'))
            before = self.kinds.get(target['id']) if target is not None else None
            if target is not None and target.get('action') == 'rollback':
                return 'undone' if before == 'redone' else 'redone'
            # Undoing a deletion brings the Skill back; "redo" would delete it again.
            if before in ('removed', 'archived'):
                return 'recovered'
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
        # A deletion that did not go to the archive left a newer version than the archived copy.
        deleted = kind == 'removed' and not (row.get('evidence') or {}).get('archived')
        if self.away(skill) and not deleted:
            return None, 'archived'
        action = {'created': 'archive', 'restored': 'archive', 'recovered': 'archive', 'edited': 'undo', 'redone': 'undo',
                  'undone': 'redo', 'removed': 'recover'}.get(kind)
        if action is None:
            return None, 'changed'
        if skill in PROTECTED_PROCESSES or not SKILL_NAME.fullmatch(skill):
            return None, 'protected'
        folders = self.folders_of(row) | {folder.name for _, folder in self.in_use(skill)}
        if ({skill} | folders) & self.official:
            return None, 'official'
        if any(self.native.locked(name) for name in {skill} | folders):
            return None, 'locked'
        if action == 'archive' and self.native.pinned(skill):
            return None, 'protected'
        if not self.untouched(row):
            return None, 'changed'
        if action == 'archive':
            # Hermes archives by the name inside the file and restores by the archived folder:
            # with two candidates it could take the wrong version.
            same = self.in_use(skill)
            if len(same) != 1 or same[0][0] != skill or self.copies[skill] or \
                    str(same[0][1] / 'SKILL.md') not in _files(row, 'after'):
                return None, 'ambiguous'
        return action, None

    def folders_of(self, row):
        """Names of the Skill folders a change touched. The history may use the name inside the file instead."""
        paths = {Path(path) for side in ('before', 'after') for path in _files(row, side)}
        active = {folder for _, folder in self.active}
        listed = {path.parent for path in paths if path.name == 'SKILL.md'}
        # Like Hermes: a SKILL.md below a support folder of another Skill is only material of that Skill.
        roots = active | {folder for folder in listed if not any(
            part.name in SUPPORT_DIRS and part.parent in active | listed for part in (folder, *folder.parents))}
        names = set()
        for path in paths:
            inside = [folder for folder in roots if path.is_relative_to(folder)]
            names |= {max(inside, key=lambda folder: len(folder.parts)).name} if inside else {part.name for part in path.parents}
        return names

    def in_use(self, skill):
        return [(name, folder) for name, folder in self.active if skill in (name, folder.name)]

    def away(self, skill):
        """Archived and not in use. An old copy may stay in the archive after the agent creates the Skill again."""
        return self.copies[skill] > 0 and not self.in_use(skill)

    def restorable(self, skill):
        if not self.away(skill):
            return 'changed'
        if skill in self.official:
            return 'official'
        if self.native.locked(skill):
            return 'locked'
        latest = self.by_id.get(self.latest.get(skill))
        if latest is not None and self.available(latest) and self.step(latest)[0] == 'recover':
            return 'newer'
        return 'ambiguous' if self.copies[skill] > 1 else None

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
        # The newest change of each Skill is what can be acted on, so it is never cut.
        newest = [item for item in listed if self.latest[_skill(item[0])] == item[0]['id']]
        older = [item for item in listed if self.latest[_skill(item[0])] != item[0]['id']]
        shown = {item[0]['id'] for item in newest + older[:max(0, MAX_ROWS - len(newest))]}
        items = []
        for row, kind, origin in (item for item in listed if item[0]['id'] in shown):
            action, reason = self.step(row)
            items.append(dict(id=row['id'], at=str(row.get('ts') or '')[:40], skill=clean(_skill(row))[:64], kind=kind,
                              origin=origin, files=len(_files(row, 'before').keys() | _files(row, 'after').keys()),
                              action=action, reason=reason, actor=(people or {}).get(row['id']),
                              capabilities={'act': action is not None}))
        archived = []
        for name in sorted(self.copies):
            if SKILL_NAME.fullmatch(name) and self.away(name):
                reason = self.restorable(name)
                archived.append(dict(skill=name, reason=reason, capabilities={'act': reason is None}))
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
        return [] if digest is None else readable(self.native.blob(digest))

    def _diff(self, before, after):
        try:
            return diff_lines(self._text(before), self._text(after))
        except (ValueError, UnicodeDecodeError):
            return None

    def apply(self, change):
        """Run one native step and return the id Hermes gave it. The caller holds `native.writing`."""
        action = change['action']
        if action == 'restore':
            skill, row = change['skill'], None
            allowed, reason = 'restore', self.restorable(skill)
        else:
            row = self.by_id.get(change['learning_id'])
            if row is None or not self.available(row):
                raise BrokerError('not_found', 404)
            skill = _skill(row)
            allowed, reason = self.step(row)
        if allowed != action or reason:
            raise BrokerError({'official': 'learning_official', 'locked': 'learning_locked', 'protected': 'learning_locked',
                               'ambiguous': 'learning_ambiguous'}.get(reason, 'learning_stale'), 409)
        if action in ('archive', 'restore'):
            done, _ = getattr(self.native, action)(skill)
        else:
            done, _ = self.native.rollback(row['id'])
        if not done:
            raise BrokerError('learning_rejected', 409)
        after = Learnings(self.home, self.native, self.official)
        if action in ('archive', 'restore'):
            confirmed = after.away(skill) if action == 'archive' else bool(after.in_use(skill)) and not after.copies[skill]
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
                         "AND (job LIKE 'learning:%' OR job LIKE 'rule:%')", (organization_id, agent_id)).fetchall()
    found = ((actor, json.loads(after or '{}')) for actor, after in rows)
    return {entry: actor for actor, after in found for entry in [after.get('entry'), *after.get('entries', [])] if entry}
