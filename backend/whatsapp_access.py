"""Versioned WhatsApp grants. This module never loads a native agent or its context."""
from contextlib import contextmanager
import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
from uuid import UUID, uuid5, NAMESPACE_URL

from backend.operations import BrokerError

ROLES = {'visitor', 'member', 'operator', 'admin'}
VOICE_ROLES = {'member', 'operator', 'admin'}
TRIGGERS = {'mention', 'either', 'both', 'all', 'observe', 'off'}
PERSON_FIELDS = {'person_id', 'name', 'role', 'enabled', 'resources', 'can_create_tasks',
                 'can_update_tasks', 'can_send', 'destinations'}
GROUP_FIELDS = {'group_id', 'alias', 'enabled', 'trigger', 'scope', 'resources',
                'react', 'typing', 'observe', 'send'}


def invalid():
    raise BrokerError('invalid_change', 400)


def uid(value):
    try:
        if not isinstance(value, str) or str(UUID(value)) != value: invalid()
    except (ValueError, TypeError, AttributeError): invalid()
    return value


def text(value, maximum=160, empty=True):
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()): invalid()
    if any(ord(c) < 32 and c not in '\n\t' for c in value): invalid()
    return value.strip()


def jid(value, group=None):
    if not isinstance(value, str): invalid()
    match = re.fullmatch(r'([0-9]{4,40}(?:-[0-9]{4,40})?)@(g\.us)', value)
    if match:
        if group is False: invalid()
        return match[1] + '@g.us'
    match = re.fullmatch(r'([0-9]{4,40})(?::[0-9]{1,5})?@(s\.whatsapp\.net|lid)', value)
    if not match or group is True: invalid()
    return match[1] + '@' + match[2]


def ids(values, maximum=100):
    if not isinstance(values, list) or len(values) > maximum: invalid()
    result = [uid(value) for value in values]
    if len(set(result)) != len(result): invalid()
    return result


def boolean(value):
    if type(value) is not bool: invalid()
    return value


def initial_policy():
    return dict(schema_version=1, enabled=True, public_chat=True, people=[], groups=[])


class AccessStore:
    def __init__(self, database, scope, clock=time.time, *, public_voice_notes=False):
        self.scope = tuple(scope)
        if len(self.scope) != 3 or self.scope[2] != 'default': invalid()
        uid(self.scope[0]); uid(self.scope[1])
        self.clock = clock
        self.public_voice_notes = public_voice_notes
        self.lock = threading.RLock()
        self.db = sqlite3.connect(database, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS wa_policy (scope TEXT PRIMARY KEY, revision INTEGER NOT NULL, policy TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS wa_directory (scope TEXT, id TEXT, kind TEXT, jid TEXT, name TEXT,
            PRIMARY KEY(scope,id), UNIQUE(scope,kind,jid));
          CREATE TABLE IF NOT EXISTS wa_changes (scope TEXT,key TEXT,actor TEXT,digest TEXT,revision INTEGER,PRIMARY KEY(scope,actor,key));
          CREATE TABLE IF NOT EXISTS wa_audit (scope TEXT,actor TEXT,revision INTEGER,created REAL);
          CREATE TABLE IF NOT EXISTS wa_events (scope TEXT,key TEXT,epoch INTEGER,state TEXT,created REAL,PRIMARY KEY(scope,key));
          CREATE TABLE IF NOT EXISTS wa_history (scope TEXT,person TEXT,chat TEXT,epoch INTEGER,role TEXT,content TEXT,created REAL,resources TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS wa_created (scope TEXT,person TEXT,chat TEXT,resource TEXT,PRIMARY KEY(scope,person,chat,resource));
          CREATE TABLE IF NOT EXISTS wa_tickets (scope TEXT,token TEXT PRIMARY KEY,context TEXT,chat TEXT,kind TEXT,expires REAL);
        ''')
        self.key = ':'.join(self.scope)
        self.db.execute('INSERT OR IGNORE INTO wa_policy VALUES(?,?,?)',
                        (self.key, 1, json.dumps(initial_policy())))

    def state(self):
        with self.lock:
            row = self.db.execute('SELECT revision,policy FROM wa_policy WHERE scope=?', (self.key,)).fetchone()
            return row['revision'], json.loads(row['policy'])

    def directory(self, kind):
        with self.lock:
            return [dict(row) for row in self.db.execute(
                'SELECT id,jid,name FROM wa_directory WHERE scope=? AND kind=? ORDER BY name,id', (self.key, kind))]

    def observe(self, kind, channel, name=''):
        if kind not in ('person', 'group'): invalid()
        channel = jid(channel, kind == 'group')
        name = text(name, 160) or ('Grupo' if kind == 'group' else 'Contato')
        identifier = str(uuid5(NAMESPACE_URL, self.key + ':' + kind + ':' + channel))
        with self.lock:
            count = self.db.execute('SELECT count(*) FROM wa_directory WHERE scope=? AND kind=?', (self.key, kind)).fetchone()[0]
            found = self.db.execute('SELECT 1 FROM wa_directory WHERE scope=? AND id=?', (self.key, identifier)).fetchone()
            if count >= (200 if kind == 'group' else 1000) and not found: raise BrokerError('policy_directory_limit', 429)
            self.db.execute('INSERT INTO wa_directory VALUES(?,?,?,?,?) ON CONFLICT(scope,id) DO UPDATE SET name=excluded.name',
                (self.key, identifier, kind, channel, name))
        return identifier

    def validate(self, policy, resource_ids):
        if not isinstance(policy, dict) or set(policy) != {'schema_version', 'enabled', 'public_chat', 'people', 'groups'}: invalid()
        if type(policy['schema_version']) is not int or policy['schema_version'] != 1: invalid()
        boolean(policy['enabled']); boolean(policy['public_chat'])
        if not isinstance(policy['people'], list) or len(policy['people']) > 500: invalid()
        if not isinstance(policy['groups'], list) or len(policy['groups']) > 200: invalid()
        # Canonicalize validated labels without mutating the caller's draft.
        policy = json.loads(json.dumps(policy))
        known = {kind: {row['id'] for row in self.directory(kind)} for kind in ('person', 'group')}
        seen, aliases = set(), set()
        for group in policy['groups']:
            if not isinstance(group, dict) or set(group) != GROUP_FIELDS: invalid()
            target = uid(group['group_id'])
            if target not in known['group'] or target in seen: invalid()
            seen.add(target)
            alias = text(group['alias'], 80).casefold()
            if alias and alias in aliases: raise BrokerError('policy_alias_conflict', 409)
            if alias: aliases.add(alias)
            group['alias'] = text(group['alias'], 80)
            if not isinstance(group['trigger'], str) or group['trigger'] not in TRIGGERS or group['scope'] not in ('public', 'selected'): invalid()
            for key in ('enabled', 'react', 'typing', 'observe', 'send'): boolean(group[key])
            if not set(ids(group['resources'])) <= resource_ids: invalid()
            if group['scope'] == 'public' and group['resources']: invalid()
        seen.clear()
        for person in policy['people']:
            if not isinstance(person, dict) or set(person) != PERSON_FIELDS: invalid()
            target = uid(person['person_id'])
            if target not in known['person'] or target in seen: invalid()
            seen.add(target); person['name'] = text(person['name'], 160)
            if not isinstance(person['role'], str) or person['role'] not in ROLES: invalid()
            for key in ('enabled', 'can_create_tasks', 'can_update_tasks', 'can_send'): boolean(person[key])
            if not set(ids(person['resources'])) <= resource_ids: invalid()
            if not set(ids(person['destinations'], 200)) <= known['group']: invalid()
            if person['role'] == 'visitor' and (person['resources'] or person['can_create_tasks'] or person['can_update_tasks'] or person['can_send'] or person['destinations']): invalid()
            if person['role'] == 'member' and (person['can_create_tasks'] or person['can_update_tasks']): invalid()
        return json.loads(json.dumps(policy))

    def save(self, body, actor, resource_ids):
        uid(actor)
        if not isinstance(body, dict) or set(body) != {'revision', 'idempotency_key', 'policy'}: invalid()
        key = uid(body['idempotency_key'])
        if not isinstance(body['revision'], str) or not re.fullmatch(r'[1-9][0-9]{0,12}', body['revision']): invalid()
        policy = self.validate(body['policy'], set(resource_ids))
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                prior = self.db.execute('SELECT * FROM wa_changes WHERE scope=? AND actor=? AND key=?', (self.key, actor, key)).fetchone()
                if prior:
                    if prior['actor'] != actor or prior['digest'] != digest: raise BrokerError('idempotency_conflict', 409)
                    self.db.execute('COMMIT'); return
                epoch, _ = self.state()
                if str(epoch) != body['revision']: raise BrokerError('policy_revision_conflict', 409)
                epoch += 1
                self.db.execute('UPDATE wa_policy SET revision=?,policy=? WHERE scope=?', (epoch, json.dumps(policy), self.key))
                self.db.execute('INSERT INTO wa_changes VALUES(?,?,?,?,?)', (self.key, key, actor, digest, epoch))
                self.db.execute('INSERT INTO wa_audit VALUES(?,?,?,?)', (self.key, actor, epoch, self.clock()))
                self.db.execute('DELETE FROM wa_tickets WHERE scope=?', (self.key,))
                # Automatic grants for tasks created during a conversation are
                # epoch-bound too; a policy save must not resurrect a removed
                # resource through an old created-task grant.
                self.db.execute('DELETE FROM wa_created WHERE scope=?', (self.key,))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK'); raise

    def decide(self, person, chat, is_group):
        boolean(is_group)
        epoch, policy = self.state()
        person = uid(person); chat = jid(chat, is_group)
        observed = next((row for row in self.directory('person') if row['id'] == person), None)
        if not observed or (not is_group and observed['jid'] != chat): return None
        p = next((row for row in policy['people'] if row['person_id'] == person), None)
        if not policy['enabled'] or (p and not p['enabled']) or (not p and not policy['public_chat']): return None
        group = None
        if is_group:
            entry = next((row for row in self.directory('group') if row['jid'] == chat), None)
            group = next((row for row in policy['groups'] if entry and row['group_id'] == entry['id']), None)
            if not group or not group['enabled'] or group['trigger'] == 'off': return None
        role = p['role'] if p else 'visitor'
        resources = set(p['resources']) if p and role != 'visitor' else set()
        if group: resources &= set(group['resources']) if group['scope'] == 'selected' else set()
        writable = bool(p and role in ('operator', 'admin') and (not group or group['scope'] == 'selected'))
        can_create = writable and p['can_create_tasks']
        if can_create:
            resources |= {row[0] for row in self.db.execute('SELECT resource FROM wa_created WHERE scope=? AND person=? AND chat=?',
                (self.key, person, chat))}
        capabilities = []
        if resources: capabilities += ['list_tasks', 'get_task']
        if can_create: capabilities += ['create_task']
        if writable and p['can_update_tasks'] and resources: capabilities += ['update_task']
        if p and p['can_send']: capabilities += ['list_destinations', 'send_message']
        if role == 'admin' and not is_group: capabilities += ['list_people', 'set_person_access']
        return dict(epoch=epoch, person_id=person, chat_id=chat, is_group=is_group, role=role,
                    resources=sorted(resources), capabilities=capabilities, group=group,
                    destinations=list(p['destinations']) if p else [])

    def current(self, context):
        with self.lock:
            if not isinstance(context, dict) or type(context.get('epoch')) is not int: return None
            try:
                decision = self.decide(context['person_id'], context['chat_id'], context['is_group'])
            except (KeyError, TypeError, ValueError, BrokerError):
                return None
            if not decision or decision['epoch'] != context['epoch']: return None
            return decision

    @contextmanager
    def authorized(self, context, action=None, resource=None):
        with self.lock:
            decision = self.current(context)
            if not decision or (action and action not in decision['capabilities']) or (resource and resource not in decision['resources']):
                raise BrokerError('policy_access_denied', 403)
            yield decision

    @staticmethod
    def dm_only(context):
        return isinstance(context, dict) and isinstance(context.get('privacy'), dict) and context['privacy'].get('dm_only') is True

    @staticmethod
    def origin_only(context):
        return isinstance(context, dict) and isinstance(context.get('privacy'), dict) and context['privacy'].get('origin_only') is True

    def _administrative_mode(self, context):
        if (context.get('admin_mode') is not True or context.get('is_group') is not False
                or context.get('resources_used')):
            raise BrokerError('policy_access_denied', 403)

    def _readers(self, resource, policy):
        """Effective WhatsApp audiences of a task under the current policy.

        The Office workspace's readers are common to every task and therefore
        cancel out of the subset comparison. Group markers represent everyone
        at that destination, independently of individual participant grants.
        """
        readers = {('person', p['person_id']) for p in policy['people']
                   if p['enabled'] and p['role'] != 'visitor' and resource in p['resources']}
        active_groups = {g['group_id']: g for g in policy['groups']
                         if g['enabled'] and g['trigger'] != 'off' and g['scope'] == 'selected'}
        readers |= {('group', group_id) for group_id, group in active_groups.items() if resource in group['resources']}
        directory = {row['jid']: row['id'] for row in self.directory('group')}
        for row in self.db.execute('SELECT person,chat FROM wa_created WHERE scope=? AND resource=?', (self.key, resource)):
            is_group = row['chat'].endswith('@g.us')
            current = self.decide(row['person'], row['chat'], is_group)
            if not current or resource not in current['resources']: continue
            readers.add(('person', row['person']))
            if is_group and directory.get(row['chat']) in active_groups:
                readers.add(('group', directory[row['chat']]))
        return readers

    def write_flow(self, context, target=None):
        """Reject private-to-broader copying before any Office mutation."""
        action = 'update_task' if target is not None else 'create_task'
        with self.authorized(context, action, target) as decision:
            if self.dm_only(context) or context.get('admin_mode') is True:
                raise BrokerError('policy_access_denied', 403)
            sources = set(context.get('resources_used', ()))
            if not sources <= set(decision['resources']): raise BrokerError('policy_access_denied', 403)
            _, policy = self.state()
            if target is not None:
                audience = self._readers(target, policy)
            else:
                audience = {('person', context['person_id'])}
                if decision['group']: audience.add(('group', decision['group']['group_id']))
            if any(not audience <= self._readers(source, policy) for source in sources):
                raise BrokerError('policy_information_flow_denied', 403)

    def target(self, context, destination, resources_used=()):
        with self.authorized(context, 'send_message') as decision:
            if self.dm_only(context): raise BrokerError('policy_access_denied', 403)
            query = text(destination, 160, False).casefold()
            _, policy = self.state(); directory = {row['id']: row for row in self.directory('group')}
            matches = [g for g in policy['groups'] if g['group_id'] in decision['destinations'] and g['enabled'] and g['send']
                       and (query == g['alias'].casefold() or query == directory.get(g['group_id'], {}).get('name', '').casefold()
                            or query == g['group_id'])]
            if len(matches) != 1: raise BrokerError('policy_destination_ambiguous' if matches else 'policy_access_denied', 409 if matches else 403)
            group = matches[0]; target = directory[group['group_id']]['jid']
            allowed = self.decide(context['person_id'], target, True)
            if not allowed or not set(resources_used) <= set(allowed['resources']): raise BrokerError('policy_access_denied', 403)
            return target

    def destinations(self, context, resources_used=()):
        """Only destinations usable by this principal and this context's data."""
        with self.authorized(context, 'list_destinations') as decision:
            if self.dm_only(context): raise BrokerError('policy_access_denied', 403)
            used = set(resources_used) | set(context.get('resources_used', ()))
            if not used <= set(decision['resources']): raise BrokerError('policy_access_denied', 403)
            _, policy = self.state()
            directory = {row['id']: row for row in self.directory('group')}
            result = []
            for group in policy['groups']:
                identifier = group['group_id']
                entry = directory.get(identifier)
                if not entry or identifier not in decision['destinations'] or not group['enabled'] or not group['send']:
                    continue
                allowed = self.decide(context['person_id'], entry['jid'], True)
                if allowed and used <= set(allowed['resources']):
                    result.append(dict(id=identifier, name=entry['name'], alias=group['alias']))
            return result

    @staticmethod
    def _within_delegation(admin, person):
        return (person['role'] != 'admin'
                and set(person['resources']) <= set(admin['resources'])
                and set(person['destinations']) <= set(admin['destinations'])
                and all(not person[key] or admin[key] for key in ('can_create_tasks', 'can_update_tasks', 'can_send')))

    def manageable_people(self, context):
        with self.authorized(context, 'list_people'):
            self._administrative_mode(context)
            context.setdefault('privacy', {})['dm_only'] = True
            _, policy = self.state()
            admin = next(row for row in policy['people'] if row['person_id'] == context['person_id'])
            grants = {row['person_id']: row for row in policy['people']}
            result = []
            for observed in self.directory('person'):
                target = observed['id']
                grant = grants.get(target)
                if target == context['person_id'] or (grant and not self._within_delegation(admin, grant)):
                    continue
                result.append(dict(person_id=target, name=grant['name'] if grant else observed['name'],
                                   role=grant['role'] if grant else 'visitor',
                                   enabled=grant['enabled'] if grant else policy['public_chat']))
            return result

    def delegate(self, context, change, idempotency_key, resource_ids):
        """DM-only attenuated delegation; never grants admin or Supabase roles.

        Both the old and proposed target grant must fit the delegator's durable
        grant. Automatically-created task grants are epoch-bound, so they cannot
        be delegated and then disappear from the admin on this policy save.
        """
        with self.authorized(context, 'set_person_access'):
            self._administrative_mode(context)
            if not isinstance(change, dict) or set(change) != PERSON_FIELDS - {'name'}: invalid()
            target = uid(change['person_id'])
            if target == context['person_id']: raise BrokerError('policy_access_denied', 403)
            epoch, policy = self.state()
            admin = next(row for row in policy['people'] if row['person_id'] == context['person_id'])
            observed = next((row for row in self.directory('person') if row['id'] == target), None)
            if not observed: raise BrokerError('policy_access_denied', 403)
            previous = next((row for row in policy['people'] if row['person_id'] == target), None)
            if previous and not self._within_delegation(admin, previous): raise BrokerError('policy_access_denied', 403)
            candidate = dict(change, name=previous['name'] if previous else observed['name'])
            if not isinstance(candidate['role'], str) or candidate['role'] not in ('visitor', 'member', 'operator'): invalid()
            ids(candidate['resources']); ids(candidate['destinations'], 200)
            for key in ('enabled', 'can_create_tasks', 'can_update_tasks', 'can_send'): boolean(candidate[key])
            if not self._within_delegation(admin, candidate): raise BrokerError('policy_access_denied', 403)
            policy['people'] = [row for row in policy['people'] if row['person_id'] != target] + [candidate]
            self.save(dict(revision=str(epoch), idempotency_key=uid(idempotency_key), policy=policy),
                      context['person_id'], resource_ids)
            fresh = self.decide(context['person_id'], context['chat_id'], False)
            if not fresh: raise BrokerError('policy_access_denied', 403)
            return fresh

    def voice_allowed(self, decision):
        return not decision['is_group'] and (self.public_voice_notes or decision['role'] in VOICE_ROLES)

    def ticket(self, context=None, chat='', kind='message', resources=(), catalog=False, message_id=None):
        with self.lock:
            if kind not in ('message', 'reaction', 'typing', 'read', 'catalog', 'voice', 'attachment', 'media') or type(catalog) is not bool: invalid()
            if kind not in ('voice', 'attachment') and message_id is not None: invalid()
            if catalog:
                if kind != 'catalog' or context is not None or chat: invalid()
            elif kind == 'catalog': invalid()
            if not catalog: chat = jid(chat)
            decision = self.current(context) if not catalog else None
            if not catalog and not decision: raise BrokerError('policy_access_denied', 403)
            if kind == 'voice' and (not self.voice_allowed(decision) or chat != decision['chat_id']):
                raise BrokerError('policy_access_denied', 403)
            if kind == 'attachment' and (decision['is_group'] or chat != decision['chat_id']
                                         or decision['role'] not in VOICE_ROLES):
                raise BrokerError('policy_access_denied', 403)
            if kind == 'media' and (chat != decision['chat_id'] or decision['role'] not in VOICE_ROLES):
                raise BrokerError('policy_access_denied', 403)
            private_dm = self.dm_only(context)
            if private_dm and (context['is_group'] or chat != context['chat_id']):
                raise BrokerError('policy_access_denied', 403)
            origin_only = self.origin_only(context)
            if origin_only and chat != context['chat_id']:
                raise BrokerError('policy_access_denied', 403)
            value = secrets.token_urlsafe(32)
            # Persist only the authoritative identity/epoch, not arbitrary
            # controller state (including its mutable resources_used set).
            snapshot = {key: context[key] for key in ('epoch', 'person_id', 'chat_id', 'is_group')} if context else None
            if snapshot is not None: snapshot['privacy'] = dict(dm_only=private_dm, origin_only=origin_only)
            resource_set = set(resources) | set(context.get('resources_used', ())) if context else set(resources)
            payload = dict(context=snapshot, resources=ids(sorted(resource_set), 1000), catalog=catalog)
            if kind in ('voice', 'attachment'): payload['message_id'] = text(message_id, 200, False)
            self.db.execute('DELETE FROM wa_tickets WHERE expires<?', (self.clock(),))
            self.db.execute('INSERT INTO wa_tickets VALUES(?,?,?,?,?,?)', (self.key, hashlib.sha256(value.encode()).hexdigest(), json.dumps(payload), chat, kind, self.clock() + 60))
            return value

    def authorize_ticket(self, value, chat='', kind='message', message_id=None):
        if not isinstance(value, str) or len(value) > 128: return False
        with self.lock:
            digest = hashlib.sha256(value.encode()).hexdigest()
            row = self.db.execute('SELECT * FROM wa_tickets WHERE scope=? AND token=? AND expires>?',
                (self.key, digest, self.clock())).fetchone()
            if not row or row['chat'] != chat or row['kind'] != kind: return False
            payload = json.loads(row['context'])
            if kind == 'catalog': return payload['catalog'] is True
            context = payload['context']; decision = self.current(context)
            if not decision: return False
            if kind in ('voice', 'attachment'):
                allowed = (self.voice_allowed(decision) if kind == 'voice' else
                           not decision['is_group'] and decision['role'] in VOICE_ROLES)
                if (not allowed or
                        chat != decision['chat_id'] or message_id != payload.get('message_id')):
                    return False
                return self.db.execute('DELETE FROM wa_tickets WHERE scope=? AND token=?', (self.key, digest)).rowcount == 1
            if self.dm_only(context) and (context['is_group'] or chat != context['chat_id']): return False
            if self.origin_only(context) and chat != context['chat_id']: return False
            if chat != context['chat_id']:
                if kind != 'message': return False
                try: self.target(context, next((r['id'] for r in self.directory('group') if r['jid'] == chat), ''), payload['resources'])
                except BrokerError: return False
            elif not set(payload['resources']) <= set(decision['resources']): return False
            if kind == 'media':
                if chat != decision['chat_id'] or decision['role'] not in VOICE_ROLES:
                    return False
                return self.db.execute('DELETE FROM wa_tickets WHERE scope=? AND token=?', (self.key, digest)).rowcount == 1
            group = decision['group']
            if kind == 'reaction' and group and not group['react']: return False
            if kind == 'typing' and group and not group['typing']: return False
            return kind in ('message', 'reaction', 'typing', 'read')

    def has_recent_reply(self, context, seconds):
        with self.authorized(context) as decision:
            return self.db.execute(
                "SELECT 1 FROM wa_history WHERE scope=? AND person=? AND chat=? AND epoch=? "
                "AND role='assistant' AND created>? LIMIT 1",
                (self.key, decision['person_id'], decision['chat_id'], decision['epoch'], self.clock() - seconds),
            ).fetchone() is not None

    def history(self, context):
        with self.authorized(context) as decision:
            if self.dm_only(context) or self.origin_only(context) or context.get('admin_mode') is True:
                raise BrokerError('policy_access_denied', 403)
            rows = self.db.execute('SELECT role,content,resources FROM wa_history WHERE scope=? AND person=? AND chat=? AND epoch=? ORDER BY created DESC,rowid DESC LIMIT 16',
                (self.key, context['person_id'], context['chat_id'], context['epoch'])).fetchall()
            # A later turn can quote earlier private tool results without
            # invoking that tool again. Preserve their resource provenance
            # before any model request or cross-destination delivery.
            used = context.setdefault('resources_used', set())
            if not isinstance(used, set): invalid()
            taint = set(used)
            for row in rows:
                taint.update(ids(json.loads(row['resources']), 1000))
            if not taint <= set(decision['resources']): raise BrokerError('policy_access_denied', 403)
            used.update(taint)
            return [dict(role=row['role'], content=row['content']) for row in reversed(rows)]

    def remember(self, context, message, response):
        with self.authorized(context) as decision:
            if self.dm_only(context) or context.get('admin_mode') is True:
                raise BrokerError('policy_access_denied', 403)
            entries = [('user', text(message, 12000)), ('assistant', text(response, 12000))]
            used = ids(sorted(context.get('resources_used', ())), 1000)
            if not set(used) <= set(decision['resources']): raise BrokerError('policy_access_denied', 403)
            for role, content in entries:
                self.db.execute('INSERT INTO wa_history VALUES(?,?,?,?,?,?,?,?)',
                    (self.key, context['person_id'], context['chat_id'], context['epoch'], role, content, self.clock(), json.dumps(used)))

    def created(self, context, resource):
        with self.authorized(context, 'create_task'):
            self.db.execute('INSERT OR IGNORE INTO wa_created VALUES(?,?,?,?)',
                (self.key, context['person_id'], context['chat_id'], uid(resource)))


def trigger_matches(trigger, event):
    mentioned = {jid(value) for value in event.get('mentioned_ids', [])}
    bot_ids = {jid(value) for value in event.get('bot_ids', [])}
    mention = bool(mentioned & bot_ids)
    reply = event.get('reply_to_bot') is True
    return {'mention': mention, 'either': mention or reply, 'both': mention and reply,
            'all': True, 'observe': False, 'off': False}[trigger]
