"""Official rules: Skills the owner approved, which the agent follows and does not change.

Hermes keeps the Skill and enforces the lock on every agent write path. Doers keeps what Hermes has
no place for: who approved which text, the earlier approved versions, and suggestions. The lock is
not a wall (a native rollback ignores it), so every read compares the files with the approved ones.
Must run inside the profile scope.
"""
import base64
import contextlib
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4


from backend.agent_admin import PROTECTED_PROCESSES
from backend.agent_learnings import MAX_FILES, MAX_LINES, MAX_TEXT, SKILL_NAME, NativeSkillHistory, diff_lines, readable
from backend.operations import BrokerError
from backend.processes import clean, clean_document, safe_bytes, safe_read, yaml

DIGEST = re.compile(r'[a-f0-9]{64}\Z')
MAX_RULE_FILES = 120
MAX_RULE_BYTES = 4 * 1024 * 1024
MAX_CONTENT = 100_000  # Hermes' own limit for a SKILL.md.
MAX_SUGGESTIONS = 50
OWNER_ACTIONS = {'approve': {'skill', 'digest'}, 'publish': {'skill', 'version', 'content'}, 'restore': {'skill', 'version'},
                 'retire': {'skill', 'version'}, 'dismiss': {'suggestion'}}
OPTIONAL = {'approve': {'suggestion'}, 'publish': {'suggestion'}, 'suggest': {'content'}}
FRONTMATTER = re.compile(r'\A\ufeff?---\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)', re.S)


def validate_rule_action(body):
    if not isinstance(body, dict) or not isinstance(body.get('action'), str):
        raise ValueError('invalid_action')
    action = body['action']
    fields = OWNER_ACTIONS.get(action) or ({'skill'} if action == 'suggest' else None)
    if fields is None:
        raise ValueError('invalid_action')
    required = fields | {'action', 'idempotency_key'}
    if not required <= set(body) <= required | OPTIONAL.get(action, set()):
        raise ValueError('invalid_fields')
    checks = {
        'skill': lambda v: SKILL_NAME.fullmatch(v), 'digest': lambda v: DIGEST.fullmatch(v),
        'content': lambda v: v.strip() and len(v) <= MAX_CONTENT and '\x00' not in v,
        'suggestion': lambda v: str(UUID(v)) == v, 'idempotency_key': lambda v: str(UUID(v)) == v}
    for name, value in body.items():
        if name == 'version':
            if type(value) is not int or not 1 <= value <= 100_000:
                raise ValueError('invalid_version')
        elif name != 'action' and (not isinstance(value, str) or not checks[name](value)):
            raise ValueError('invalid_' + name)
    return body


class NativeRules(NativeSkillHistory):
    """The native calls an official rule needs beyond the history. `native_admin_smoke` checks them."""
    def __init__(self):
        super().__init__()
        try:
            from tools import skill_manager_tool
            if not (all(callable(getattr(self.usage, name, None)) for name in ('set_locked', 'is_locked')) and
                    all(callable(getattr(self.ledger, name, None)) for name in ('capture_before', 'record_mutation')) and
                    callable(getattr(skill_manager_tool, '_edit_skill', None))):
                raise ImportError('Unknown Skill lock')
            self.transient = frozenset(self.ledger.TRANSIENT_DIRS)
        except (ImportError, AttributeError, TypeError):
            raise BrokerError('learning_unsupported', 501) from None
        self.edit_skill = skill_manager_tool._edit_skill

    def set_lock(self, skill, locked):
        """Hermes keys the lock by folder name and never refuses the person's own edits."""
        try:
            self.usage.is_locked(skill)
        except Exception:
            # Writing over an unreadable record would drop the locks of every other Skill.
            raise BrokerError('rule_lock_unreadable', 409) from None
        if not self.usage.set_locked(skill, locked) or bool(self.usage.is_locked(skill)) is not locked:
            raise BrokerError('readback_failed')

    def is_set(self, skill):
        try:
            return bool(self.usage.is_locked(skill))
        except Exception:
            return False  # An unreadable record protects nothing the panel can vouch for.

    @contextlib.contextmanager
    def recorded(self, skill, folder):
        """Leave the change in Hermes' own history, like its editor and commands do."""
        before, result = self.ledger.capture_before(folder), {}
        try:
            yield result
        except BaseException:
            # A change that stopped halfway also belongs in the history, so what was removed can be found.
            with contextlib.suppress(Exception):
                if (self.ledger.capture_before(folder) or []) != (before or []):
                    self.ledger.record_mutation('edit', skill, before=before or [], after_root=folder, actor='user')
            raise
        result['entry'] = self.ledger.record_mutation('edit', skill, before=before or [], after_root=folder, actor='user')

    def edit(self, skill, content):
        return self.edit_skill(skill, content).get('success') is True


def _walk(root, parts, create=False):
    """Open a folder below `root` without ever following a link. The caller closes it."""
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    for part in parts:
        try:
            if create:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, 0o755, dir_fd=directory)
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
        finally:
            os.close(directory)
        directory = child
    return directory


def safe_write(root, relative, raw, mode):
    *folders, name = Path(relative).parts
    directory, temporary = _walk(root, folders, create=True), f'.{uuid4().hex}.tmp'
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw)
                os.fchmod(stream.fileno(), mode)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temporary, dir_fd=directory)
            raise
    finally:
        os.close(directory)


def safe_unlink(root, relative, keep):
    """Remove a file and the folders it leaves empty, up to `keep`."""
    path, remove = Path(relative), os.unlink
    while path != Path(keep):
        directory = _walk(root, path.parts[:-1])
        try:
            remove(path.name, dir_fd=directory)
        except OSError:
            if remove is os.unlink:
                raise
            return  # Not empty.
        finally:
            os.close(directory)
        path, remove = path.parent, os.rmdir


def package(home, folder, transient=frozenset(), others=(), complete=True):
    """{relative path: (bytes, mode)} of one Skill, or an error when the panel cannot vouch for all of it.
    `others` are the folders Hermes lists as Skills: one inside this folder is free to learn and is not part of it."""
    found, total = {}, 0
    for directory, subdirs, files in os.walk(folder, followlinks=False):
        links = [name for name in subdirs if (Path(directory) / name).is_symlink()]
        subdirs[:] = sorted(name for name in subdirs if name not in transient and name not in links and
                            Path(directory) / name not in others)
        if links:
            raise BrokerError('rule_unsupported_files', 409)
        for name in sorted(files):
            path = Path(directory) / name
            if name.endswith('.pyc'):
                continue
            try:
                raw = safe_bytes(home, path, MAX_RULE_BYTES)
            except (OSError, ValueError):
                raise BrokerError('rule_unsupported_files', 409) from None
            total += len(raw)
            if len(found) >= MAX_RULE_FILES or total > MAX_RULE_BYTES:
                raise BrokerError('rule_unsupported_files', 409)
            found[path.relative_to(folder).as_posix()] = (raw, stat.S_IMODE(path.lstat().st_mode) & 0o777)
    if complete and 'SKILL.md' not in found:
        raise BrokerError('rule_missing', 409)
    return found


def essence(item):
    """What counts as a difference: the content and whether it runs, not who may read it."""
    return item and (item[0], bool(item[1] & stat.S_IXUSR))


def fingerprint(files):
    value = [[name, hashlib.sha256(raw).hexdigest(), bool(mode & stat.S_IXUSR)] for name, (raw, mode) in sorted(files.items())]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def pack(files):
    return json.dumps({name: [base64.b64encode(raw).decode(), mode] for name, (raw, mode) in files.items()})


def unpack(value):
    return {name: (base64.b64decode(raw), mode) for name, (raw, mode) in json.loads(value).items()}


def split_text(raw):
    """(frontmatter, body) of a SKILL.md. The panel edits the body; the name and description stay."""
    text = raw.decode('utf-8')
    match = FRONTMATTER.match(text)
    return (text[:match.end()], text[match.end():]) if match else ('', text)


def hides_something(text):
    return clean_document(text) != '\n'.join(text.splitlines())


def compare(before, after):
    """What changed between two packages, already filtered, in the shape the panel draws."""
    files, room, budget = [], MAX_LINES, MAX_TEXT
    names = sorted((name for name in before.keys() | after.keys() if essence(before.get(name)) != essence(after.get(name))),
                   key=lambda name: (name != 'SKILL.md', name))
    for name in names[:MAX_FILES]:
        old, new = before.get(name), after.get(name)
        try:
            lines = diff_lines(readable(old[0]) if old else [], readable(new[0]) if new else [])
        except (ValueError, UnicodeDecodeError):
            lines = None
        kept = []
        for line in (lines or [])[:room]:
            if (budget := budget - len(line[1])) < 0:
                break
            kept.append(line)
        room -= len(kept)
        files.append(dict(name=clean(name)[:180], readable=lines is not None, lines=kept, truncated=len(kept) < len(lines or []),
                          state='added' if old is None else 'removed' if new is None else 'changed'))
    return {'files': files, 'omitted': max(0, len(names) - MAX_FILES)}


def create_tables(db):
    db.execute('CREATE TABLE IF NOT EXISTS official_rules (id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL, '
               'profile TEXT NOT NULL, skill TEXT NOT NULL, folder TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL, '
               'was_locked INTEGER NOT NULL, '
               'UNIQUE (organization, agent, profile, skill))')
    db.execute('CREATE TABLE IF NOT EXISTS official_versions (rule TEXT NOT NULL, version INTEGER NOT NULL, files TEXT NOT NULL, '
               'digest TEXT NOT NULL, author TEXT NOT NULL, approved_at TEXT NOT NULL, PRIMARY KEY (rule, version))')
    db.execute('CREATE TABLE IF NOT EXISTS official_suggestions (id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL, '
               'profile TEXT NOT NULL, skill TEXT NOT NULL, content TEXT, version INTEGER, author TEXT NOT NULL, created_at TEXT NOT NULL, '
               'status TEXT NOT NULL, decided_by TEXT, decided_at TEXT)')


def official_skills(db, scope):
    return {row[0] for row in db.execute("SELECT skill FROM official_rules WHERE organization=? AND agent=? AND profile=? "
                                         "AND status='active'", scope)}


def _now():
    return datetime.now(timezone.utc).isoformat()


class OfficialRules:
    """One organization, agent and profile."""
    def __init__(self, home, native, db, scope):
        self.home, self.native, self.db, self.scope = Path(home), native, db, scope
        self.folders, self.names = {}, {}
        for name, folder in native.active(self.home):
            self.names[folder] = name
            self.folders.setdefault(folder.name, []).append(folder)

    # Reading

    def rule(self, skill, any_status=False):
        row = self.db.execute('SELECT id,skill,folder,version,status,was_locked FROM official_rules WHERE organization=? AND agent=? '
                              'AND profile=? AND skill=?', (*self.scope, skill)).fetchone()
        if row is None or (row[4] != 'active' and not any_status):
            return None
        return dict(zip(('id', 'skill', 'folder', 'version', 'status', 'was_locked'), row))

    def version(self, rule, number):
        row = self.db.execute('SELECT files,digest FROM official_versions WHERE rule=? AND version=?', (rule['id'], number)).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        return unpack(row[0]), row[1]

    def repeated(self, skill):
        """Hermes finds a Skill by its folder or by the name inside the file, and gives up when two answer."""
        folders = self.folders.get(skill, [])
        known = {skill} | {self.names[folder] for folder in folders}
        return len(folders) > 1 or any(folder not in folders and {name, folder.name} & known for folder, name in self.names.items())

    def installed(self, skill):
        """The one folder in use for this name, and its files."""
        folders = self.folders.get(skill, [])
        if self.repeated(skill):
            raise BrokerError('rule_ambiguous', 409)
        if not folders:
            raise BrokerError('rule_missing', 409)
        return folders[0], package(self.home, folders[0], self.native.transient, self.names)

    def state(self, rule):
        try:
            _, files = self.installed(rule['skill'])
        except BrokerError as exc:
            return {'rule_missing': 'missing', 'rule_ambiguous': 'ambiguous'}.get(exc.code, 'changed')
        digest = self.db.execute('SELECT digest FROM official_versions WHERE rule=? AND version=?',
                                 (rule['id'], rule['version'])).fetchone()[0]
        if fingerprint(files) != digest:
            return 'changed'
        return 'current' if self.native.is_set(rule['skill']) else 'unlocked'

    def disabled(self):
        """Names switched off in this profile, or an empty set when the file cannot be read."""
        try:
            config = yaml.safe_load(safe_read(self.home, self.home / 'config.yaml', 512 * 1024)) or {}
            names = (config.get('skills') or {}).get('disabled') or []
            return set([names] if isinstance(names, str) else map(str, names))
        except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError):
            return set()

    def snapshot(self):
        off, rules = self.disabled(), []
        for (skill,) in self.db.execute("SELECT skill FROM official_rules WHERE organization=? AND agent=? AND profile=? AND "
                                        "status='active' ORDER BY skill", self.scope).fetchall():
            rule = self.rule(skill)
            author, at = self.db.execute('SELECT author,approved_at FROM official_versions WHERE rule=? AND version=?',
                                         (rule['id'], rule['version'])).fetchone()
            folders = self.folders.get(skill, [])
            known = {skill} | {self.names[f] for f in folders} | {f.relative_to(self.home / 'skills').as_posix() for f in folders}
            rules.append(dict(skill=skill, version=rule['version'], state=self.state(rule), enabled=not known & off,
                              actor=author, at=at))
        taken = {rule['skill'] for rule in rules}
        candidates = sorted(name for name, folders in self.folders.items() if not self.repeated(name) and self.allowed(name) and
                            self.names[folders[0]] not in PROTECTED_PROCESSES and name not in taken)
        suggestions = [dict(id=i, skill=skill, change=content is not None, actor=author, at=at) for i, skill, content, author, at in
                       self.db.execute("SELECT id,skill,content,author,created_at FROM official_suggestions WHERE organization=? AND "
                                       "agent=? AND profile=? AND status='open' ORDER BY created_at DESC", self.scope).fetchall()]
        return dict(source='doers-control', rules=rules, candidates=candidates, suggestions=suggestions,
                    applies_to='future_sessions')

    @staticmethod
    def allowed(skill):
        return bool(SKILL_NAME.fullmatch(skill)) and skill not in PROTECTED_PROCESSES

    def detail(self, skill, number=None, suggestion=None):
        """The approved text (or the text in use, before approval), its history and any difference found."""
        rule, files, digest = self.rule(skill), None, None
        with contextlib.suppress(BrokerError):
            _, files = self.installed(skill)
            digest = fingerprint(files)
        if rule is None and files is None:
            # Say why it cannot become a rule instead of an empty page.
            self.installed(skill)
        approved = self.version(rule, rule['version'])[0] if rule else files
        result = dict(source='doers-control', skill=skill, version=rule['version'] if rule else None, digest=digest,
                      state=self.state(rule) if rule else None, files=len(approved), versions=[], changes=None, compared=None)
        try:
            _, body = split_text(approved['SKILL.md'][0])
            result |= dict(text=clean_document(body)[:MAX_TEXT], editable=not hides_something(body) and len(body) <= MAX_CONTENT)
        except UnicodeDecodeError:
            result |= dict(text=None, editable=False)
        if rule:
            result['versions'] = [dict(version=v, actor=a, at=at) for v, a, at in self.db.execute(
                'SELECT version,author,approved_at FROM official_versions WHERE rule=? ORDER BY version DESC LIMIT 50',
                (rule['id'],)).fetchall()]
            if number is not None:
                result |= dict(compared=number, changes=compare(approved, self.version(rule, number)[0]))
            elif result['state'] == 'changed' and files is not None:
                result['changes'] = compare(approved, files)
        if suggestion is not None:
            row = self.suggestion(suggestion)
            if row['skill'] != skill:
                raise BrokerError('not_found', 404)
            result['suggestion'] = dict(id=row['id'], content=row['content'], version=row['version'], actor=row['author'], at=row['created_at'])
        return result

    def suggestion(self, identifier):
        row = self.db.execute("SELECT id,skill,content,version,author,created_at FROM official_suggestions WHERE id=? AND organization=? AND "
                              "agent=? AND profile=? AND status='open'", (identifier, *self.scope)).fetchone()
        if row is None:
            raise BrokerError('rule_suggestion_closed', 409)
        return dict(zip(('id', 'skill', 'content', 'version', 'author', 'created_at'), row))

    # Changing. The caller holds `native.writing(skill)`.

    def apply(self, change, actor):
        action, skill = change['action'], change.get('skill')
        if skill is not None and not self.allowed(skill):
            raise BrokerError('rule_protected', 409)
        suggestion = self.suggestion(change['suggestion']) if 'suggestion' in change else None
        if suggestion and skill is not None and suggestion['skill'] != skill:
            raise BrokerError('invalid_change', 400)
        if suggestion and action != 'dismiss' and (suggestion['content'] is None) is not (action == 'approve'):
            raise BrokerError('invalid_change', 400)  # Approving the text in use does not answer a suggested text.
        entry = None
        if action == 'dismiss':
            self.decide(suggestion, 'rejected', actor)
        elif action == 'suggest':
            self.suggest(skill, change.get('content'), actor)
        elif action == 'approve':
            self.approve(skill, change['digest'], actor)
        else:
            rule = self.rule(skill)
            if rule is None:
                raise BrokerError('rule_stale', 409)
            entry = getattr(self, action)(rule, change, actor)
        if suggestion and action != 'dismiss':
            self.decide(suggestion, 'approved', actor)
        return entry

    def suggest(self, skill, content, actor):
        rule = self.rule(skill)
        if (content is None) is (rule is not None):
            raise BrokerError('rule_stale', 409)  # A change needs a rule; a proposal for a new rule must not have one.
        if content is None:
            self.installed(skill)
        elif hides_something(content):
            raise BrokerError('rule_sensitive', 409)
        count = self.db.execute("SELECT count(*) FROM official_suggestions WHERE organization=? AND agent=? AND profile=? AND "
                                "status='open'", self.scope).fetchone()[0]
        if count >= MAX_SUGGESTIONS:
            raise BrokerError('rule_too_many_suggestions', 409)
        self.db.execute('INSERT INTO official_suggestions VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL)',
                        (str(uuid4()), *self.scope, skill, content, rule and rule['version'], actor, _now(), 'open'))

    def decide(self, suggestion, status, actor):
        self.db.execute('UPDATE official_suggestions SET status=?,decided_by=?,decided_at=? WHERE id=?',
                        (status, actor, _now(), suggestion['id']))

    def store(self, rule, files, actor):
        """Record an approved version and make it the current one, in one step."""
        last = self.db.execute('SELECT max(version) FROM official_versions WHERE rule=?', (rule['id'],)).fetchone()[0] or 0
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('INSERT INTO official_versions VALUES (?,?,?,?,?,?)',
                            (rule['id'], last + 1, pack(files), fingerprint(files), actor, _now()))
            self.db.execute("INSERT INTO official_rules VALUES (?,?,?,?,?,?,?,'active',?) ON CONFLICT (id) DO UPDATE SET "
                            "folder=excluded.folder, version=excluded.version, status='active', was_locked=excluded.was_locked",
                            (rule['id'], *self.scope, rule['skill'], rule['folder'], last + 1, rule['was_locked']))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def approve(self, skill, digest, actor):
        """The text in use becomes the rule, exactly as the owner saw it."""
        self.installed(skill)
        locked = self.native.is_set(skill)
        self.native.set_lock(skill, True)  # First, so the agent cannot change it between the reading and the approval.
        try:
            folder, files = self.installed(skill)
            if fingerprint(files) != digest:
                raise BrokerError('rule_stale', 409)
            previous = self.rule(skill, any_status=True)
            if previous and previous['status'] == 'active' and self.version(previous, previous['version'])[1] == digest:
                return  # Already the approved text; only the lock was missing.
            if previous and previous['status'] == 'active':
                locked = bool(previous['was_locked'])
            self.store({'id': previous['id'] if previous else str(uuid4()), 'skill': skill, 'was_locked': int(locked),
                        'folder': folder.relative_to(self.home / 'skills').as_posix()}, files, actor)
        except BaseException:
            if not locked and self.rule(skill) is None:
                self.native.set_lock(skill, False)
            raise

    def publish(self, rule, change, actor):
        """New text for the rule. The rest of the Skill stays as approved."""
        if rule['version'] != change['version']:
            raise BrokerError('rule_stale', 409)
        folder, files = self.installed(rule['skill'])
        if fingerprint(files) != self.version(rule, rule['version'])[1]:
            raise BrokerError('rule_changed', 409)
        try:
            front, body = split_text(files['SKILL.md'][0])
        except UnicodeDecodeError:
            raise BrokerError('rule_unsupported_files', 409) from None
        content = change['content'].replace('\r\n', '\n').strip() + '\n'
        if hides_something(body) or hides_something(content):
            raise BrokerError('rule_sensitive', 409)
        text = front + ('\n' if body.startswith(('\n', '\r\n')) else '') + content
        if text.encode() == files['SKILL.md'][0]:
            raise BrokerError('rule_unchanged', 409)
        self.native.set_lock(rule['skill'], True)
        with self.native.recorded(rule['skill'], folder) as record:
            if not self.native.edit(rule['skill'], text):
                raise BrokerError('rule_rejected', 409)
        wanted = files | {'SKILL.md': (text.encode(), files['SKILL.md'][1])}
        self.confirm(rule['skill'], wanted)
        self.store(rule, wanted, actor)
        return record['entry']

    def restore(self, rule, change, actor):
        """Put an approved version back. An older one is a new approval, so the history stays in order."""
        wanted, digest = self.version(rule, change['version'])
        folders = self.folders.get(rule['skill'], [])
        if self.repeated(rule['skill']):
            raise BrokerError('rule_ambiguous', 409)
        folder, entry = folders[0] if folders else self.home / 'skills' / rule['folder'], None
        if folder.is_symlink() or folder.exists() and not folder.is_dir():
            raise BrokerError('rule_unsupported_files', 409)
        present = package(self.home, folder, self.native.transient, self.names, complete=False)
        nested = [f.relative_to(folder) for f in self.names if f != folder and f.is_relative_to(folder)]
        if any(Path(name).is_relative_to(other) for name in wanted for other in nested):
            raise BrokerError('rule_unsupported_files', 409)  # Another Skill lives there now.
        self.native.set_lock(rule['skill'], True)
        if fingerprint(present) != digest:
            relative = folder.relative_to(self.home)
            with self.native.recorded(rule['skill'], folder) as record:
                try:
                    for name in present.keys() - wanted.keys():
                        safe_unlink(self.home, relative / name, relative)
                    for name in sorted(wanted, key=lambda name: name == 'SKILL.md'):  # The Skill appears complete.
                        if essence(present.get(name)) != essence(wanted[name]):
                            safe_write(self.home, relative / name, *wanted[name])
                except OSError:
                    raise BrokerError('readback_failed') from None
            entry = record['entry']
        self.confirm(rule['skill'], wanted)
        if change['version'] != rule['version']:
            self.store(rule, wanted, actor)
        return entry

    def retire(self, rule, change, actor):
        """The Skill stays as it is and its lock goes back to what it was. Approved versions are kept."""
        if rule['version'] != change['version']:
            raise BrokerError('rule_stale', 409)
        if self.folders.get(rule['skill']) or self.native.is_set(rule['skill']):
            self.native.set_lock(rule['skill'], bool(rule['was_locked']))
        self.db.execute("UPDATE official_rules SET status='retired' WHERE id=?", (rule['id'],))

    def confirm(self, skill, wanted):
        _, files = OfficialRules(self.home, self.native, self.db, self.scope).installed(skill)
        if fingerprint(files) != fingerprint(wanted):
            raise BrokerError('readback_failed')


def skill_of_rule(change, rules):
    return change['skill'] if 'skill' in change else rules.suggestion(change['suggestion'])['skill']
