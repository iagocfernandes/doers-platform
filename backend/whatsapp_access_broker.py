"""Trusted WhatsApp controller: owner administration, public model, explicit work APIs.

Gateway events have no path into a native AIAgent. Model calls never receive
credentials, native history, private persona or arbitrary tool execution.
"""
import argparse
import base64
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import hashlib
import http.client
import json
import os
from pathlib import Path
import queue
import re
import socket
import socketserver
import sqlite3
import struct
import threading
import time
from uuid import uuid5, NAMESPACE_URL

from backend.operations import BrokerError, OperationClient
from backend.clickup_write import AGENDA_PAIR_TOOL, UPDATE_TOOL as CLICKUP_UPDATE_TOOL
from backend.crm_workbook import FILENAME as CRM_WORKBOOK_FILENAME, OPERATION as CRM_WORKBOOK_OPERATION, requested_crm_workbook
from backend.connected_read_catalog import (
    ACTIONS as BASE_READ_ACTIONS, CLICKUP_TASK_DETAIL_TOOL, GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL,
    GUSTAVO_ORG, GUSTAVO_PERSONAL_TASK_LIST,
)
from backend.connected_google_actions import (
    GOOGLE_SUPER_READ_ACTIONS, READ_ACTIONS as GOOGLE_READ_ACTIONS, WRITE_ACTIONS as GOOGLE_WRITE_ACTIONS,
    provider_hint, requested_toolkit,
)
from backend.gmail_send import SEND_TOOL as GMAIL_SEND_TOOL, mentioned_recipients
from backend.memory_view import memory_payload
from backend.google_calendar_read import CalendarClient, TOOL_NAME as CALENDAR_TOOL
from backend.whatsapp_access import AccessStore, initial_policy, jid, text, uid, trigger_matches
from backend.whatsapp_reminders import TOOL as REMINDER_TOOL, group_reminder_requested, schedule_reminder
from backend.whatsapp_public_chat import (
    ACTION_SCHEMAS, DelegationApplied, PublicAccessDenied, PublicResponder,
)
from backend.tenant_integrations import OAUTH_NOTICE_ID, OAUTH_NOTICE_LIMIT, hosted_url, toolkit_id
from backend.whatsapp_oauth import (
    ADDITIONAL_ACTIONS, ADDITIONAL_PROVIDERS, PROVIDERS as OAUTH_PROVIDERS, account_alias,
    active_integrations_request, additional_account_target, direct_request as direct_oauth_request,
    inventory_alias, inventory_name, natural_additional_disconnect_request,
    parse_oauth_provider_reply, oauth_provider_clarification, voice_connection_needs_clarification,
)
from backend.whatsapp_outbound_media import MediaUpload, TOOL as FILE_TOOL, decode_content
from backend.work_document import plain_text

CONNECTED_READ_ACTIONS = {**BASE_READ_ACTIONS, **GOOGLE_READ_ACTIONS, **GOOGLE_SUPER_READ_ACTIONS}
ADDITIONAL_ACCOUNT_READ_ONLY = 'Só consigo consultar dados nessa conta por aqui. Nenhuma alteração foi feita.'
PRIVATE_CLICKUP_READ_TOOLS = (GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL, CLICKUP_TASK_DETAIL_TOOL)
CLICKUP_WRITE_OPERATIONS = {'whatsapp_clickup_prepare_task', 'whatsapp_clickup_confirm_task'}
OAUTH_NOTICE_OPERATIONS = {'whatsapp_oauth_notice_rows', 'whatsapp_oauth_notice_status'}
ACTIVE_INTEGRATIONS_OPERATION = 'whatsapp_active_integrations'
CONNECTION_VOICE_CLARIFICATION = (
    'Qual ferramenta você quis conectar? Escreva “Conectar” seguido do nome da ferramenta. '
    'Se for outra conta, inclua “com apelido” e o apelido que você quer usar.'
)
CONNECTION_CLARIFICATION_SECONDS = 5 * 60
CONNECTION_CANCEL = re.compile(r'(?:cancelar|cancele|cancela|desisto|deixa pra l[aá]|deixa para l[aá])[.!]?', re.IGNORECASE)
ADDITIONAL_DISCONNECT_SECONDS = 5 * 60
ADDITIONAL_DISCONNECT_CONFIRM = re.compile(r'confirmo[.!]?', re.IGNORECASE)
ADDITIONAL_DISCONNECT_CHANGED = 'A conexão mudou. Peça a desconexão novamente para confirmar a conta atual.'
GROUP_INTEGRATION_OPERATIONS = CLICKUP_WRITE_OPERATIONS | {
    'whatsapp_agent_read_tools', 'whatsapp_agent_read_execute', 'whatsapp_google_write_execute',
    CRM_WORKBOOK_OPERATION,
}
GROUP_CONTEXT_LIMIT = 200
GROUP_HISTORY_TOOL = 'read_doers_gustavo_group_history'
GROUP_CONTEXT_SECRET = re.compile(
    r'\b(?:senha|password|passcode|api[ _-]?key|token|credencia(?:l|is)|'
    r'acesso\s+(?:ao\s+)?clickup)\b|\b(?:sk|ghp|xox[baprs])[-_][A-Za-z0-9_-]{12,}|'
    r'https?://[^\s/?#]+:[^\s/@]+@', re.IGNORECASE,
)


def group_context_entry(message):
    if not message or GROUP_CONTEXT_SECRET.search(message):
        return ''
    return message[:1000]

DOERS_TASK_ACTIONS = frozenset(('list_tasks', 'get_task', 'create_task', 'update_task'))
ADMIN_ACTIONS = frozenset(('list_people', 'set_person_access'))
ATTACHMENT_BYTES = 4 * 1024 * 1024
VOICE_BYTES = 1024 * 1024
GREETING_PAUSE_SECONDS = 30 * 60
GREETING = re.compile(r'(oi|olá|ola|bom dia|boa tarde|boa noite)(?:[, ]+steve)?[.!?]*', re.IGNORECASE)
ROUTINE_CANCEL = re.compile(r'(?:cancele|pare) (?:os lembretes|as rotinas)(?: do whatsapp)?[.!]?', re.IGNORECASE)
ROUTINE_CREATE = re.compile(r'^(?:steve[, ]+)?(?:(?:quero|consegue|pode) )?'
    r'(?:criar?|crie|configurar?|configure|agendar?|agende) (?:um |uma )?(?:cron|rotina|lembrete)\b', re.IGNORECASE)
CLICKUP_REQUEST = re.compile(
    r'^(?:(?:oi +)?steve[, ]+)?(?:(?:conectei|reconectei|acabei de conectar) +(?:(?:no|ao|o|meu) +)?clickup[,.; ]+)?'
    r'(?:por favor[, ]+)?(?:me +)?(?:crie|cria|adicione|adiciona|registre|registra|anote|anota|'
    r'(?:você +)?(?:pode|consegue|poderia|tente) +criar|'
    r'(?:quero|preciso) +(?:criar|que (?:você +)?crie))\b *',
    re.IGNORECASE,
)
CLICKUP_EDIT_REQUEST = re.compile(
    r'^(?:(?:oi +)?steve[, ]+)?(?:por favor[, ]+)?(?:me +)?'
    r'(?:(?:você +)?(?:pode|consegue|poderia|quero|preciso)(?: +que (?:você +)?)? +)?'
    r'(?:edite|edita|editar|atualize|atualiza|atualizar|altere|altera|alterar|renomeie|renomeia|renomear|'
    r'mude|mudar|troque|trocar|defina|definir|marque|marcar|conclua|concluir|reabra|reabrir|corrija|corrigir)\b',
    re.IGNORECASE,
)
CLICKUP_TASK_LINK = re.compile(
    r'https://app\.clickup\.com/(?:[0-9]+/(?:v/)?)?t/([A-Za-z0-9_-]{1,180})(?=[/?#\s)>.,;\]"”]|$)',
    re.IGNORECASE,
)
CLICKUP_NO_EDIT = re.compile(
    r'\b(?:só (?:consulte|leia)|somente leitura)\b|\b(?:sem (?:editar|alterar|atualizar)|'
    r'n[aã]o (?:edite|altere|atualize)) nada[.!?]*$', re.IGNORECASE,
)
CLICKUP_DESTINATION = re.compile(
    r'\b(?:(?:na|no|em outra|para a) +(?:lista|espaço|pasta)|https://app\.clickup\.com/)', re.IGNORECASE,
)
CLICKUP_WRITE_CORRECTION = re.compile(
    r'^(?:na verdade,? +)?(?:você|vc) +(?:já +)?tem acesso ao clickup '
    r'para (?:a )?criação de tarefas(?: +também)?[,.;] +', re.IGNORECASE,
)
CLICKUP_ATTACHMENT_DESTINATION = re.compile(
    r'\b(?:(?:nesta|nessa|naquela|esta|essa|aquela) (?:lista|pasta|espaço)|'
    r'(?:no|na|do|da) (?:print|imagem|anexo)|acima)\b', re.IGNORECASE,
)
CLICKUP_TASK = re.compile(r'(?:(?:a|uma|outra|nova|mais uma) +)?tarefa\b', re.IGNORECASE)
CLICKUP_QUOTED_TASK_TITLE = re.compile(r' *[“"]([^“”"\r\n]{1,240})(?:[”"][.!]?)?')
CLICKUP_REPEAT_DESTINATION = re.compile(
    r' *(?:(?:usando|seguindo) +)?(?:o +)?mesmo (?:caminho|destino)(?: +de antes)?[.!?]?',
    re.IGNORECASE,
)
CLICKUP_REMINDER = re.compile(r'(?:um +)?lembrete\b', re.IGNORECASE)
CLICKUP_OTHER_DESTINATION = re.compile(
    r'\b(?:no|na|em|pelo|pela) +(?:app +)?(?:doers|notion|jira|trello|asana|linear|todoist|monday|slack|whatsapp)\b'
    r'|\bnest[ea] +(?:canal|chat|conversa)\b',
    re.IGNORECASE,
)


def clickup_request_context(message, default_clickup):
    """Recognize a direct request in the current user message."""
    explicit_clickup = bool(re.search(r'\bclickup\b', message, re.IGNORECASE))
    links = tuple(dict.fromkeys(CLICKUP_TASK_LINK.findall(message)))
    edit = CLICKUP_EDIT_REQUEST.match(message)
    if edit and (links or re.search(r'\btarefa\b', message[edit.end():], re.IGNORECASE)):
        if CLICKUP_NO_EDIT.search(message) or not (
                explicit_clickup or (default_clickup and not CLICKUP_OTHER_DESTINATION.search(message))):
            return {}
        return {'clickup_task_update_requested': True, 'clickup_update_targets': links}
    command_text = CLICKUP_WRITE_CORRECTION.sub('', message, count=1)
    command = CLICKUP_REQUEST.match(command_text)
    if not command:
        return {}
    details = command_text[command.end():]
    if explicit_clickup:
        details = re.sub(r'^no +clickup +', '', details, count=1, flags=re.IGNORECASE)
    if explicit_clickup and CLICKUP_REMINDER.match(details):
        return {'clickup_reminder_requested': True}
    task = CLICKUP_TASK.match(details)
    if not task or (not explicit_clickup and
                    (not default_clickup or CLICKUP_OTHER_DESTINATION.search(details))):
        return {}
    destination = details[task.end():]
    title = CLICKUP_QUOTED_TASK_TITLE.fullmatch(destination)
    if title and title[1].strip():
        return {'clickup_task_requested': True, 'clickup_default_title': title[1].strip()}
    if CLICKUP_REPEAT_DESTINATION.fullmatch(destination) or not destination.strip(' .!?'):
        return {'clickup_task_needs_title': True}
    return {'clickup_task_requested': True}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def additional_disconnect_intent(message, oauth):
    if oauth and oauth[0] not in ('ask_disconnect', 'ask_disconnect_account'):
        return None
    return natural_additional_disconnect_request(message)


class AccessController:
    def __init__(self, store, office, bridge=None, responder_factory=PublicResponder, managed=False,
                 voice_transcriber=None, calendar=None, calendar_actors=None,
                 shared_integrations=None, knowledge=None, group_integration_chats=(), context_group=None,
                 group_archive=(), group_dm_readers=(), cron_people=(), additional_account_people=(),
                 oauth_notice_people=(), agenda_pilot_people=(), agenda_read_pilot_person=None,
                 connection_pilot_people=()):
        self.store, self.office = store, office
        self.bridge = bridge or self.bridge_request
        self.responder_factory, self.managed = responder_factory, managed
        self.voice_transcriber = voice_transcriber
        self.calendar = calendar
        self.shared_integrations = shared_integrations
        self.group_integration_chats = frozenset(jid(chat, True) for chat in group_integration_chats)
        self.context_group = jid(context_group, True) if context_group else None
        self.group_archive = tuple(group_archive) if self.context_group else ()
        self.group_dm_readers = frozenset(uid(reader) for reader in group_dm_readers)
        self.knowledge = knowledge
        self.calendar_actors = {uid(person): uid(actor) for person, actor in (calendar_actors or {}).items()}
        self.cron_people = frozenset(uid(person) for person in cron_people)
        if not isinstance(additional_account_people, (list, tuple)):
            raise ValueError('invalid WhatsApp additional account allowlist')
        self.additional_account_people = frozenset(uid(person) for person in additional_account_people)
        if not isinstance(oauth_notice_people, (list, tuple)):
            raise ValueError('invalid WhatsApp OAuth notice allowlist')
        self.oauth_notice_people = frozenset(uid(person) for person in oauth_notice_people)
        if not self.oauth_notice_people <= self.additional_account_people:
            raise ValueError('WhatsApp OAuth notices require additional account access')
        if not isinstance(agenda_pilot_people, (list, tuple)):
            raise ValueError('invalid WhatsApp agenda pilot allowlist')
        self.agenda_pilot_people = frozenset(uid(person) for person in agenda_pilot_people)
        self.agenda_read_pilot_person = uid(agenda_read_pilot_person) if agenda_read_pilot_person is not None else None
        if not isinstance(connection_pilot_people, (list, tuple)):
            raise ValueError('invalid WhatsApp connection pilot allowlist')
        self.connection_pilot_people = frozenset(uid(person) for person in connection_pilot_people)
        self.ready = {}
        self.events = queue.Queue(maxsize=32)
        self.worker = None
        self.catalog_lock = threading.Lock()
        self.catalog_checked = 0
        with self.store.lock:
            self.store.db.executescript('''
                CREATE TABLE IF NOT EXISTS wa_inbox (scope TEXT,key TEXT,epoch INTEGER,payload TEXT,state TEXT,created REAL,
                    PRIMARY KEY(scope,key));
                CREATE TABLE IF NOT EXISTS wa_dm_routines (
                    scope TEXT, person TEXT, chat TEXT, message TEXT, hour INTEGER, minute INTEGER,
                    weekdays INTEGER, next_run REAL, PRIMARY KEY(scope,person,chat,message,hour,minute,weekdays));
                CREATE TABLE IF NOT EXISTS wa_oauth_notices (
                    scope TEXT NOT NULL, person TEXT NOT NULL, notice_id TEXT NOT NULL, state TEXT NOT NULL,
                    PRIMARY KEY(scope,person,notice_id));
                CREATE TABLE IF NOT EXISTS wa_additional_disconnect (
                    scope TEXT NOT NULL, person TEXT NOT NULL, chat TEXT NOT NULL, epoch INTEGER NOT NULL,
                    event_key TEXT NOT NULL, alias TEXT, connection_revision TEXT, expires REAL NOT NULL,
                    toolkit TEXT, PRIMARY KEY(scope,person,chat));
                CREATE TABLE IF NOT EXISTS wa_connection_clarification (
                    scope TEXT NOT NULL, person TEXT NOT NULL, chat TEXT NOT NULL, epoch INTEGER NOT NULL,
                    expires REAL NOT NULL, PRIMARY KEY(scope,person,chat));
                CREATE TABLE IF NOT EXISTS wa_observed (scope TEXT,chat TEXT,epoch INTEGER,content TEXT,created REAL);
            ''')
            pending_columns = {row[1] for row in self.store.db.execute('PRAGMA table_info(wa_additional_disconnect)')}
            if 'toolkit' not in pending_columns:
                self.store.db.execute('ALTER TABLE wa_additional_disconnect ADD COLUMN toolkit TEXT')
            if self.context_group:
                self.store.db.execute('''CREATE TABLE IF NOT EXISTS wa_group_context (
                    scope TEXT, chat TEXT, epoch INTEGER, message_id TEXT, content TEXT, created REAL,
                    PRIMARY KEY(scope,chat,epoch,message_id))''')

    def group_context(self, context):
        with self.store.authorized(context) as decision:
            if not decision['group'] or decision['chat_id'] != self.context_group:
                return []
            rows = self.store.db.execute('''
                SELECT content FROM (
                    SELECT content, created FROM wa_group_context WHERE scope=? AND chat=? AND epoch=?
                    UNION ALL
                    SELECT content, created FROM wa_history WHERE scope=? AND chat=? AND epoch=?
                        AND role='user' AND resources='[]' AND person<>?
                ) ORDER BY created DESC LIMIT 16
            ''', (self.store.key, decision['chat_id'], decision['epoch'],
                  self.store.key, decision['chat_id'], decision['epoch'], decision['person_id'])).fetchall()
        return [entry for row in reversed(rows) if (entry := group_context_entry(row[0]))]

    def private_group_context(self, context):
        if not getattr(self, 'context_group', None) or context['person_id'] not in self.group_dm_readers:
            return None
        decision = self.store.decide(context['person_id'], self.context_group, True)
        return decision if decision and decision['epoch'] == context['epoch'] else None

    def runtime_ready(self):
        now = self.store.clock()
        return self.managed and all(surface in self.ready and 0 <= now - self.ready[surface] < 75
                                    for surface in ('python', 'bridge'))

    def bridge_request(self, method, path, body=None, ticket=None):
        upload = isinstance(body, MediaUpload)
        connection = http.client.HTTPConnection('127.0.0.1', 3000, timeout=120 if upload else 8)
        headers = {'Content-Type': 'application/json'}
        if ticket: headers['X-Doers-Ticket'] = ticket
        try:
            if upload:
                headers = body.headers(ticket)
                payload = body.data
            else:
                payload = None if body is None else json.dumps(body)
            connection.request(method, path, payload, headers)
            response = connection.getresponse()
            if path == '/doers/attachment' and response.status == 200:
                data = response.read(ATTACHMENT_BYTES + 1)
                if 0 < len(data) <= ATTACHMENT_BYTES:
                    return response.getheader('X-Doers-Media-Type'), data
                raise BrokerError('policy_bridge_unavailable', 503)
            if path == '/doers/voice' and response.status == 200 and response.getheader('Content-Type') == 'application/octet-stream':
                audio = response.read(VOICE_BYTES + 1)
                if 0 < len(audio) <= VOICE_BYTES:
                    return audio
                raise BrokerError('policy_bridge_unavailable', 503)
            raw = response.read(262145)
            if response.status != 200 or len(raw) > 262144: raise BrokerError('policy_bridge_unavailable', 503)
            return json.loads(raw)
        except (OSError, ValueError, http.client.HTTPException):
            raise BrokerError('policy_bridge_unavailable', 503) from None
        finally:
            connection.close()

    def sync_groups(self):
        if not self.runtime_ready() or self.store.clock() - self.catalog_checked < 15: return
        with self.catalog_lock:
            if self.store.clock() - self.catalog_checked < 15: return
            token = self.store.ticket(kind='catalog', catalog=True)
            result = self.bridge('GET', '/doers/groups', ticket=token)
            rows = result.get('groups') if isinstance(result, dict) else None
            if not isinstance(rows, list) or len(rows) > 250: raise BrokerError('policy_bridge_unavailable', 503)
            for row in rows:
                self.store.observe('group', row.get('id'), row.get('name', 'Grupo'))
            self.catalog_checked = self.store.clock()

    def work(self, operation, person=None, **kwargs):
        actor = person or str(uuid5(NAMESPACE_URL, self.store.key + ':catalog-owner'))
        return self.office.request(operation, *self.store.scope[:2], actor_id=actor, **kwargs)

    def resource_catalog(self):
        result, offset = [], 0
        while len(result) < 500:
            data = self.work('office_work_list', limit=100, offset=offset)
            rows = data.get('work_items')
            if not isinstance(rows, list): raise BrokerError('policy_resources_unavailable', 503)
            result.extend(dict(id=uid(row['id']), title=text(row['title'], 160)) for row in rows)
            if not data.get('has_more'): break
            offset += len(rows)
            if not rows: break
        return result[:500]

    def snapshot(self):
        try: self.sync_groups()
        except BrokerError: pass  # Preserve known grants if WhatsApp is reconnecting.
        epoch, policy = self.store.state()
        def catalog(kind):
            result = []
            for row in self.store.directory(kind):
                raw = row['jid'].split('@')[0]
                label = '+' + raw if row['jid'].endswith('@s.whatsapp.net') else (
                    'Identificador WhatsApp · ' + raw[-6:] if kind == 'person' else 'Grupo do WhatsApp conectado')
                result.append(dict(id=row['id'], name=row['name'], label=label))
            return result
        return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.store.scope),
            revision=str(epoch), policy=policy, people_catalog=catalog('person'), groups_catalog=catalog('group'),
            resources_catalog=self.resource_catalog(), capabilities=dict(runtime_ready=self.runtime_ready(),
                managed=self.managed, can_edit=True, hot_reload=True,
                voice_notes=self.managed and self.voice_transcriber is not None,
                public_voice_notes=self.managed and self.voice_transcriber is not None and self.store.public_voice_notes,
                supported_actions=sorted(ACTION_SCHEMAS)), observed_at=stamp())

    def admin(self, operation, organization_id, agent_id, profile_id, actor_id, body=None):
        if (organization_id, agent_id, profile_id) != self.store.scope: raise BrokerError('not_found', 404)
        uid(actor_id)
        if operation == 'whatsapp_access_save':
            if not self.runtime_ready(): raise BrokerError('policy_runtime_pending', 409)
            self.store.save(body, actor_id, {r['id'] for r in self.resource_catalog()})
        elif operation != 'whatsapp_access_get' or body is not None: raise BrokerError('invalid_change', 400)
        return self.snapshot()

    def ingress(self, event, *, connection_transcript=False):
        fields = {'message_id', 'sender_id', 'chat_id', 'text', 'mentioned_ids', 'bot_ids',
                  'reply_to_bot', 'from_me', 'is_group', 'group_name', 'has_media'}
        if not self.managed or not isinstance(event, dict) or set(event) - {'voice_note', 'attachment'} != fields: raise BrokerError('invalid_change', 400)
        attachment = event.get('attachment', False)
        if type(attachment) is not bool or (attachment and not event['has_media']):
            raise BrokerError('invalid_change', 400)
        voice_note = event.get('voice_note', False)
        if type(voice_note) is not bool or (voice_note and not event['has_media']): raise BrokerError('invalid_change', 400)
        for field in ('reply_to_bot', 'from_me', 'is_group', 'has_media'):
            if type(event[field]) is not bool: raise BrokerError('invalid_change', 400)
        if event['from_me']: return dict(accepted=True)
        message_id = text(event['message_id'], 200, False)
        message = text(event['text'], 16000)
        chat = jid(event['chat_id'], event['is_group']); sender = jid(event['sender_id'], False)
        if not event['is_group'] and sender != chat:
            raise BrokerError('policy_access_denied', 403)
        for field in ('mentioned_ids', 'bot_ids'):
            if not isinstance(event[field], list) or len(event[field]) > 32: raise BrokerError('invalid_change', 400)
            for value in event[field]: jid(value, False)
        name = text(event['group_name'], 160)
        with self.store.lock:
            person = self.store.observe('person', sender)
            if event['is_group']:
                if not name:
                    name = next((r['name'] for r in self.store.directory('group') if r['jid'] == chat), '')
                self.store.observe('group', chat, name)
            decision = self.store.decide(person, chat, event['is_group'])
            if not decision: return dict(accepted=True)
            group = decision['group']
            if group and not trigger_matches(group['trigger'], event):
                if chat == self.context_group:
                    entry = group_context_entry(message)
                    if entry:
                        key = (self.store.key, chat, decision['epoch'])
                        self.store.db.execute('INSERT OR IGNORE INTO wa_group_context VALUES(?,?,?,?,?,?)',
                            (*key, message_id, entry, self.store.clock()))
                        self.store.db.execute('''DELETE FROM wa_group_context WHERE scope=? AND chat=? AND rowid NOT IN
                            (SELECT rowid FROM wa_group_context WHERE scope=? AND chat=? ORDER BY rowid DESC LIMIT ?)''',
                            (self.store.key, chat, self.store.key, chat, GROUP_CONTEXT_LIMIT))
                    return dict(accepted=True)
                if message and (group['observe'] or group['trigger'] == 'observe'):
                    self.store.db.execute('INSERT INTO wa_observed VALUES(?,?,?,?,?)',
                        (self.store.key, chat, decision['epoch'], message[:4000], self.store.clock()))
                    self.store.db.execute('DELETE FROM wa_observed WHERE scope=? AND rowid NOT IN '
                        '(SELECT rowid FROM wa_observed WHERE scope=? ORDER BY rowid DESC LIMIT 200)', (self.store.key, self.store.key))
                return dict(accepted=True)
            if not message and not event['has_media']: return dict(accepted=True)
            event_key = hashlib.sha256((chat + ':' + sender + ':' + message_id).encode()).hexdigest()
            prior = self.store.db.execute('SELECT 1 FROM wa_events WHERE scope=? AND key=?', (self.store.key, event_key)).fetchone()
            if prior: return dict(accepted=True)
            disconnect_intent, short_confirmation = None, False
            if self.additional_account_access(decision):
                short_confirmation = (not event['has_media']
                                      and ADDITIONAL_DISCONNECT_CONFIRM.fullmatch(message) is not None)
                if not short_confirmation:
                    self.clear_additional_disconnect(decision)
                    if not event['has_media']:
                        disconnect_intent = additional_disconnect_intent(message, self.direct_oauth_request(message, decision))
            if self.events.full(): raise BrokerError('policy_busy', 429)
            pending = self.store.db.execute("SELECT count(*) FROM wa_inbox WHERE scope=? AND state IN ('queued','running') AND json_extract(payload,'$.context.person_id')=?",
                (self.store.key, person)).fetchone()[0]
            recent = self.store.db.execute('SELECT count(*) FROM wa_inbox WHERE scope=? AND created>?',
                (self.store.key, self.store.clock() - 60)).fetchone()[0]
            if pending or recent >= 20: raise BrokerError('policy_busy', 429)
            work = dict(context=decision, event_key=event_key, message_id=message_id,
                        text=message[:12000], has_media=event['has_media'], voice_note=voice_note, attachment=attachment)
            if connection_transcript:
                work['connection_transcript'] = True
            if disconnect_intent:
                work['additional_disconnect_intent'] = disconnect_intent
            if short_confirmation:
                work['additional_disconnect_confirmation'] = True
            if chat in self.group_integration_chats:
                mentioned = {jid(value, False) for value in event['mentioned_ids']}
                bots = {jid(value, False) for value in event['bot_ids']}
                for bot in mentioned & bots:
                    prefix = '@' + bot.split('@', 1)[0]
                    following = message[len(prefix):len(prefix) + 1]
                    if message.startswith(prefix) and (following.isspace() or following == ','):
                        work['addressed_request'] = message[len(prefix):12000].lstrip(',').lstrip()
                        break
            self.store.db.execute('BEGIN IMMEDIATE')
            try:
                self.store.db.execute('INSERT INTO wa_events VALUES(?,?,?,?,?)',
                    (self.store.key, event_key, decision['epoch'], 'queued', self.store.clock()))
                self.store.db.execute('INSERT INTO wa_inbox VALUES(?,?,?,?,?,?)',
                    (self.store.key, event_key, decision['epoch'], json.dumps(work), 'queued', self.store.clock()))
                if disconnect_intent and disconnect_intent[0]:
                    # Later messages can invalidate the request while its account status is being checked.
                    self.store.db.execute('INSERT INTO wa_additional_disconnect '
                        '(scope,person,chat,epoch,event_key,expires) VALUES(?,?,?,?,?,?)',
                        (self.store.key, person, chat, decision['epoch'], event_key,
                         self.store.clock() + ADDITIONAL_DISCONNECT_SECONDS))
                self.store.db.execute('COMMIT')
            except Exception:
                self.store.db.execute('ROLLBACK'); raise
            self.events.put_nowait(work)
        return dict(accepted=True)

    def gateway(self, operation, **body):
        if operation == 'whatsapp_health' and not body:
            with self.store.lock:
                counts = dict(self.store.db.execute("SELECT state,count(*) FROM wa_inbox WHERE scope=? "
                    "AND state IN ('queued','running') GROUP BY state", (self.store.key,)).fetchall())
            return dict(managed=self.managed, ready=self.runtime_ready(),
                        queue_count=counts.get('queued', 0) + counts.get('running', 0),
                        queued_count=counts.get('queued', 0), running_count=counts.get('running', 0))
        if operation == 'whatsapp_runtime_ready' and set(body) == {'surface', 'version'}:
            if body['surface'] not in ('python', 'bridge') or type(body['version']) is not int or body['version'] != 1:
                raise BrokerError('invalid_change', 400)
            self.ready[body['surface']] = self.store.clock()
            return dict(accepted=True)
        if operation == 'whatsapp_event' and set(body) == {'event'}: return self.ingress(body['event'])
        if operation == 'whatsapp_reminder_ticket' and set(body) == {'chat_id', 'sender_id', 'kind'}:
            if body['kind'] != 'message' or not self.runtime_ready() or self.store.scope[0] != GUSTAVO_ORG:
                raise BrokerError('policy_access_denied', 403)
            chat, sender = jid(body['chat_id']), jid(body['sender_id'], False)
            with self.store.lock:
                context = self.reminder_context(chat, sender)
                return {'ticket': self.store.ticket(context, chat, 'message')}
        if operation.startswith('whatsapp_native_'):
            return self.native_private_request(operation, body)
        if operation == 'whatsapp_send_authorize' and set(body) == {'ticket', 'chat_id', 'kind'}:
            return dict(allowed=self.managed and self.store.authorize_ticket(body['ticket'], body['chat_id'], body['kind']))
        if operation == 'whatsapp_groups_authorize' and set(body) == {'ticket'}:
            return dict(allowed=self.managed and self.store.authorize_ticket(body['ticket'], kind='catalog'))
        if operation == 'whatsapp_attachment_authorize' and set(body) == {'ticket', 'chat_id', 'message_id'}:
            return dict(allowed=self.managed and self.store.authorize_ticket(
                body['ticket'], body['chat_id'], 'attachment', message_id=body['message_id']))
        if operation == 'whatsapp_voice_authorize' and set(body) == {'ticket', 'chat_id', 'message_id'}:
            return dict(allowed=self.managed and self.voice_transcriber is not None and
                        self.store.authorize_ticket(body['ticket'], body['chat_id'], 'voice', body['message_id']))
        raise BrokerError('invalid_change', 400)

    def native_private_request(self, operation, body):
        fields = {
            'whatsapp_native_ingress': {'text'},
            'whatsapp_native_connection_event': {'message_id', 'text'},
            'whatsapp_native_route': set(),
            'whatsapp_native_ticket': {'kind'},
            'whatsapp_native_cron_ticket': {'kind'},
            'whatsapp_native_cron_read_tools': set(),
            'whatsapp_native_cron_read_execute': {'tool_name', 'arguments'},
            'whatsapp_native_cron_manage': {'action'},
            'whatsapp_native_read_tools': {'preferred_toolkit'},
            'whatsapp_native_group_history': set(),
            'whatsapp_native_read_execute': {'tool_name', 'arguments'},
            'whatsapp_native_write_execute': {'tool_name', 'arguments', 'message_id', 'request_text'},
        }.get(operation)
        if fields is None or set(body) != fields | {'chat_id', 'sender_id'}:
            raise BrokerError('invalid_change', 400)
        if (not self.runtime_ready() or self.store.scope[0] != GUSTAVO_ORG
                or os.environ.get('DOERS_WHATSAPP_NATIVE_PRIVATE') != '1'):
            raise BrokerError('policy_access_denied', 403)
        chat = jid(body['chat_id'], False)
        sender = jid(body['sender_id'], False)
        if sender != chat:
            raise BrokerError('policy_access_denied', 403)
        with self.store.lock:
            person = self.store.db.execute(
                "SELECT id FROM wa_directory WHERE scope=? AND kind='person' AND jid=?", (self.store.key, sender)
            ).fetchone()
            context = self.store.decide(person[0], chat, False) if person else None
            if not context or not self.private_agent_access(context):
                raise BrokerError('policy_access_denied', 403)
            context['privacy'] = {'dm_only': True}
            person_id = context['person_id']
            cron_owner = context['role'] == 'admin' and (person_id in self.calendar_actors or person_id in self.cron_people)
            context['native_cron'] = operation.startswith('whatsapp_native_cron_')
            if context['native_cron'] and not cron_owner:
                raise BrokerError('policy_access_denied', 403)
            if operation == 'whatsapp_native_connection_event':
                message = text(body['text'], 12000, False)
                message_id = text(body['message_id'], 200, False)
                if not self.connection_pilot_access(context):
                    return {'handled': False}
                event_key = hashlib.sha256((chat + ':' + sender + ':' + message_id).encode()).hexdigest()
                prior = self.store.db.execute('SELECT 1 FROM wa_events WHERE scope=? AND key=?',
                                              (self.store.key, event_key)).fetchone()
                if prior:
                    return {'handled': True}
                uncertain = voice_connection_needs_clarification(message)
                oauth = None if uncertain else self.direct_oauth_request(message, context)
                if not (uncertain or oauth and oauth[0] in ('link', 'add') or self.connection_followup(message, context)):
                    self.clear_connection_clarification(context)
                    return {'handled': False}
                self.ingress(dict(message_id=message_id, sender_id=sender, chat_id=chat, text=message,
                    mentioned_ids=[], bot_ids=[], reply_to_bot=False, from_me=False, is_group=False,
                    group_name='', has_media=True), connection_transcript=True)
                return {'handled': True}
            if operation == 'whatsapp_native_ingress':
                message = text(body['text'], 16000)
                oauth = self.direct_oauth_request(message, context)
                if self.connection_followup(message, context):
                    return {'allowed': False}
                if message.strip():
                    self.clear_connection_clarification(context)
                if (message.casefold().startswith('acessos:') or oauth or requested_crm_workbook(message)
                        or not cron_owner and (ROUTINE_CANCEL.fullmatch(message) or ROUTINE_CREATE.match(message))
                        or re.fullmatch(r'confirmar tarefa [a-f0-9]{8}', message, re.IGNORECASE)):
                    return {'allowed': False}
                if self.additional_account_access(context):
                    if (active_integrations_request(message)
                            or ADDITIONAL_DISCONNECT_CONFIRM.fullmatch(message)
                            or additional_disconnect_intent(message, oauth)):
                        return {'allowed': False}
                    self.clear_additional_disconnect(context)
                return {'allowed': True}
            if operation == 'whatsapp_native_route':
                _, policy = self.store.state()
                name = next(p['name'] for p in policy['people'] if p['person_id'] == context['person_id'])
                parts = name.split()
                first_name = parts[0] if parts and re.fullmatch(r"[^\W\d_]+(?:['-][^\W\d_]+)*", parts[0]) else ''
                route = {'allowed': True, 'first_name': first_name}
                if self.agenda_pilot_access(context):
                    route['agenda_pilot'] = True
                if self.connection_pilot_access(context):
                    route['connection_pilot'] = True
                return route
            if operation == 'whatsapp_native_group_history':
                group = self.private_group_context(context)
                if not group:
                    raise BrokerError('policy_access_denied', 403)
                return {'group_name': 'Doers & Gustavo', 'archive': self.group_archive,
                        'recent': self.group_context(group)}
            if operation == 'whatsapp_native_ticket':
                if body['kind'] not in ('message', 'typing', 'read', 'media'):
                    raise BrokerError('policy_access_denied', 403)
                return {'ticket': self.store.ticket(context, chat, body['kind'])}
            if operation == 'whatsapp_native_cron_ticket':
                if body['kind'] != 'message':
                    raise BrokerError('policy_access_denied', 403)
                return {'ticket': self.store.ticket(context, chat, 'message')}
            if operation == 'whatsapp_native_cron_manage':
                if body['action'] not in ('create', 'list', 'update', 'pause', 'resume'):
                    raise BrokerError('policy_access_denied', 403)
                return {'allowed': True}
        if operation in ('whatsapp_native_read_tools', 'whatsapp_native_cron_read_tools'):
            preferred = body.get('preferred_toolkit')
            options = {'preferred_toolkit': preferred} if preferred in (
                'clickup', 'gmail', 'googlecalendar', 'googlesheets', 'googlesuper') else {}
            available = self.shared_tool_request('whatsapp_agent_read_tools', context, **options)
            reads = [name for name in available.get('tools', []) if name in CONNECTED_READ_ACTIONS]
            if operation == 'whatsapp_native_cron_read_tools':
                return {'tools': [name for name in reads if name != CLICKUP_TASK_DETAIL_TOOL]}
            with self.store.lock:
                if self.private_group_context(context):
                    reads.append(GROUP_HISTORY_TOOL)
            writes = [name for name in available.get('write_tools', []) if name in GOOGLE_WRITE_ACTIONS]
            if 'clickup_list_workspaces' in reads:
                writes.extend(('clickup_prepare_task', CLICKUP_UPDATE_TOOL))
                if self.agenda_pilot_access(context):
                    writes.append(AGENDA_PAIR_TOOL)
            writes.append(REMINDER_TOOL)
            result = {'tools': [*reads, *writes], 'cron_allowed': cron_owner}
            if account_tools := available.get('account_tools'):
                result['account_tools'] = account_tools
            return result
        if operation == 'whatsapp_native_write_execute':
            return self.native_private_write(context, body)
        if operation == 'whatsapp_native_cron_read_execute' and body['tool_name'] == CLICKUP_TASK_DETAIL_TOOL:
            raise BrokerError('policy_access_denied', 403)
        if body['tool_name'] not in CONNECTED_READ_ACTIONS or not isinstance(body['arguments'], dict):
            raise BrokerError('invalid_change', 400)
        return self.shared_tool_request('whatsapp_agent_read_execute', context, tool_name=body['tool_name'],
                                        arguments=body['arguments'])

    def native_private_write(self, context, body):
        name, args = body['tool_name'], body['arguments']
        message_id = text(body['message_id'], 200, False)
        request_text = text(body['request_text'], 16000, False)
        if not isinstance(name, str) or not isinstance(args, dict):
            raise BrokerError('invalid_change', 400)
        if name == REMINDER_TOOL:
            return self.schedule_reminder(context, message_id, args)
        if self.additional_account_access(context) and additional_account_target(request_text):
            return {'error': ADDITIONAL_ACCOUNT_READ_ONLY}
        if name == AGENDA_PAIR_TOOL:
            if not self.agenda_pilot_access(context):
                raise BrokerError('policy_access_denied', 403)
            operation_id = str(uuid5(NAMESPACE_URL, json.dumps(
                (*self.store.scope, context['person_id'], context['chat_id'], message_id, 'clickup_prepare_task', ''))))
            return self.shared_tool_request('whatsapp_clickup_agenda_pair', context,
                idempotency_key=operation_id, epoch=context['epoch'], arguments=args)
        if name in ('clickup_prepare_task', CLICKUP_UPDATE_TOOL):
            from backend.clickup_write import validate_create_task, validate_update_task
            create = name == 'clickup_prepare_task'
            arguments = (validate_create_task({'list_id': GUSTAVO_PERSONAL_TASK_LIST, **args})
                         if create else validate_update_task(args))
            target = '' if create else arguments['task_id']
            operation_id = str(uuid5(NAMESPACE_URL, json.dumps(
                (*self.store.scope, context['person_id'], context['chat_id'], message_id, name, target))))
            return self.shared_tool_request('whatsapp_clickup_native_write', context,
                idempotency_key=operation_id, epoch=context['epoch'], arguments=arguments)
        if name not in GOOGLE_WRITE_ACTIONS:
            raise BrokerError('invalid_change', 400)
        if name == GMAIL_SEND_TOOL:
            # Reuse the managed path's recipient rule using the original inbound text.
            addresses = {address.casefold() for field in ('to', 'cc', 'bcc')
                         for address in args.get(field, []) if isinstance(address, str)}
            if not addresses or not addresses <= mentioned_recipients(request_text):
                return {'error': 'Informe o endereço de cada destinatário diretamente nesta conversa.'}
        parts = [context['chat_id'], message_id, name]
        if name != GMAIL_SEND_TOOL:
            parts.append(args)
        operation_id = hashlib.sha256(json.dumps(parts, sort_keys=True, allow_nan=False).encode()).hexdigest()
        return self.shared_tool_request('whatsapp_google_write_execute', context,
            tool_name=name, arguments=args, operation_id=operation_id)

    def reminder_context(self, chat, sender):
        is_group = chat.endswith('@g.us')
        person = self.store.db.execute(
            "SELECT id FROM wa_directory WHERE scope=? AND kind='person' AND jid=?",
            (self.store.key, sender),
        ).fetchone()
        context = self.store.decide(person[0], chat, is_group) if person else None
        if not context or context['role'] not in ('admin', 'operator', 'member'):
            raise BrokerError('policy_access_denied', 403)
        context['privacy'] = {'origin_only': True}
        return context

    def schedule_reminder(self, context, event_key, args):
        if self.store.scope[0] != GUSTAVO_ORG:
            raise BrokerError('policy_access_denied', 403)
        with self.store.authorized(context):
            if context['role'] not in ('admin', 'operator', 'member'):
                raise BrokerError('policy_access_denied', 403)
            if result := context.get('turn_state', {}).get('whatsapp_reminder'):
                return result
            row = self.store.db.execute(
                "SELECT jid FROM wa_directory WHERE scope=? AND kind='person' AND id=?",
                (self.store.key, context['person_id']),
            ).fetchone()
            if not row:
                raise BrokerError('policy_access_denied', 403)
            result = schedule_reminder(context['chat_id'], row[0], event_key, args, self.store.clock())
            if 'turn_state' in context:
                context['turn_state']['whatsapp_reminder'] = result
            return result

    def authorize(self, stage, context):
        decision = self.store.current(context)
        return bool(self.managed and decision and set(context.get('resources_used', ())) <= set(decision['resources']))

    def calendar_actor(self, context):
        if self.calendar is None or context['is_group'] or context['role'] != 'admin' or context.get('admin_mode'):
            return None
        return self.calendar_actors.get(context['person_id'])

    def private_agent_access(self, context):
        if not self.shared_integrations or context.get('is_group') is not False or context.get('admin_mode'):
            return False
        decision = self.store.current(context)
        return bool(decision and decision['role'] in ('admin', 'operator', 'member'))

    def group_agent_access(self, context):
        if (not self.shared_integrations or context.get('is_group') is not True
                or context.get('chat_id') not in self.group_integration_chats or context.get('admin_mode')):
            return False
        decision = self.store.current(context)
        return bool(decision and decision['role'] in ('admin', 'operator', 'member'))

    def additional_account_access(self, context):
        if (context.get('person_id') not in getattr(self, 'additional_account_people', ())
                or not self.managed or not self.shared_integrations or context.get('is_group') is not False
                or context.get('admin_mode') or context.get('native_cron')):
            return False
        decision = self.store.current(context)
        return bool(decision and decision['role'] in ('admin', 'operator'))

    def oauth_notice_access(self, context):
        return (context.get('person_id') in self.oauth_notice_people and self.runtime_ready()
                and self.additional_account_access(context))

    def agenda_pilot_access(self, context):
        return (context.get('person_id') in getattr(self, 'agenda_pilot_people', ()) and context.get('is_group') is False
                and not context.get('native_cron') and context.get('role') in ('admin', 'operator'))

    def connection_pilot_access(self, context):
        if (context.get('person_id') not in getattr(self, 'connection_pilot_people', ()) or not self.managed
                or not self.private_agent_access(context) or context.get('native_cron')):
            return False
        decision = self.store.current(context)
        if not decision or decision['role'] not in ('admin', 'operator'):
            return False
        with self.store.lock:
            actor = self.store.db.execute("SELECT jid FROM wa_directory WHERE scope=? AND kind='person' AND id=?",
                                          (self.store.key, context['person_id'])).fetchone()
        return bool(actor and actor[0] == context['chat_id'])

    def direct_oauth_request(self, message, context):
        return direct_oauth_request(message, natural_connections=self.connection_pilot_access(context))

    def clear_connection_clarification(self, context):
        if context.get('person_id') not in getattr(self, 'connection_pilot_people', ()):
            return
        with self.store.lock:
            self.store.db.execute('DELETE FROM wa_connection_clarification WHERE scope=? AND person=? AND chat=?',
                                  self.additional_disconnect_scope(context))

    def connection_followup(self, message, context):
        if not self.connection_pilot_access(context):
            return False
        with self.store.lock:
            row = self.store.db.execute('SELECT epoch,expires FROM wa_connection_clarification '
                'WHERE scope=? AND person=? AND chat=?', self.additional_disconnect_scope(context)).fetchone()
            if not row:
                return False
            if (row[0] != context['epoch'] or row[1] <= self.store.clock()
                    or not self.connection_pilot_access(context)):
                self.clear_connection_clarification(context)
                return False
        return bool(CONNECTION_CANCEL.fullmatch(message.strip()) or parse_oauth_provider_reply(message))

    def resolve_connection_request(self, message, context, oauth):
        """Consume only a current direct request or an actor-bound short answer."""
        followup = self.connection_followup(message, context)
        self.clear_connection_clarification(context)
        if followup and not oauth:
            context['privacy']['dm_only'] = True
            if CONNECTION_CANCEL.fullmatch(message.strip()):
                return None, 'Pedido de conexão cancelado.'
            return ('link', parse_oauth_provider_reply(message)), None
        if (oauth == ('link', None) and self.connection_pilot_access(context)
                and oauth_provider_clarification(message)):
            with self.store.authorized(context):
                self.store.db.execute('INSERT OR REPLACE INTO wa_connection_clarification VALUES(?,?,?,?,?)',
                    (*self.additional_disconnect_scope(context), context['epoch'],
                     self.store.clock() + CONNECTION_CLARIFICATION_SECONDS))
        return oauth, None

    def additional_disconnect_scope(self, context):
        return self.store.key, context['person_id'], context['chat_id']

    def clear_additional_disconnect(self, context):
        self.store.db.execute('DELETE FROM wa_additional_disconnect WHERE scope=? AND person=? AND chat=?',
                              self.additional_disconnect_scope(context))

    def additional_disconnect_status(self, context, toolkit, alias):
        result = self.shared_tool_request('whatsapp_oauth', context, action='status_account',
                                          toolkit=toolkit, alias=alias)
        if result.get('toolkit') == toolkit and result.get('alias') == alias:
            return result
        return {}

    @staticmethod
    def additional_disconnect_label(toolkit, alias):
        label = 'pessoal' if alias == 'pessoal' else f'“{alias}”'
        return f'{label} do {ADDITIONAL_PROVIDERS[toolkit][0]}'

    @staticmethod
    def additional_disconnect_candidates(registered, aliases):
        if not aliases:
            return registered
        spoken = aliases[0]
        exact = [account for account in registered if account[1] == spoken]
        # A spoken nickname may name one part of the registered alias, as “teste” for “teste-iago”.
        return exact or [account for account in registered if spoken in re.split(r'[-_]', account[1])]

    def prepare_additional_disconnect(self, context, intent):
        context['privacy']['dm_only'] = True
        provider_mentioned, aliases = intent[0], tuple(intent[1])
        toolkits = tuple(intent[2]) if len(intent) > 2 else ('googlesuper',)
        if not provider_mentioned:
            return 'Qual ferramenta e conta você quer desconectar? Por exemplo, “Quero desconectar o Google Super pessoal”.'
        if not toolkits or any(toolkit not in ADDITIONAL_PROVIDERS for toolkit in toolkits):
            return 'Qual ferramenta e conta você quer desconectar? Por exemplo, “Quero desconectar o Gmail pessoal”.'
        names = ' ou '.join(ADDITIONAL_PROVIDERS[toolkit][0] for toolkit in toolkits)
        try:
            registered = []
            for toolkit in toolkits:
                listing = self.shared_tool_request('whatsapp_oauth', context, action='list_accounts', toolkit=toolkit)
                rows = listing.get('accounts')
                if listing.get('toolkit') != toolkit or listing.get('state') != 'accounts' or not isinstance(rows, list):
                    return f'Não consegui consultar as contas do {names} agora.'
                registered.extend(sorted({
                    (toolkit, row['alias']) for row in rows if isinstance(row, dict) and row.get('state') == 'registered'
                    and account_alias(row.get('alias')) and account_alias(row['alias']) == row['alias']
                }))
            candidates = self.additional_disconnect_candidates(registered, aliases)
            if len(candidates) != 1:
                if not registered:
                    return f'Nenhuma conta adicional do {names} está cadastrada para desconexão.'
                if len(toolkits) == 1:
                    options = ', '.join(f'“{alias}”' for _, alias in registered)
                    return (f'Qual conta do {names} você quer desconectar? Apelidos cadastrados: {options}. '
                            'Inclua o apelido ao pedir a desconexão.')
                options = ', '.join(f'“{alias}” ({ADDITIONAL_PROVIDERS[toolkit][0]})' for toolkit, alias in registered)
                return (f'Qual conta você quer desconectar? Contas adicionais cadastradas: {options}. '
                        'Inclua a ferramenta e o apelido ao pedir a desconexão.')
            toolkit, alias = candidates[0]
            status = self.additional_disconnect_status(context, toolkit, alias)
        except BrokerError:
            return f'Não consegui consultar a conexão do {names} agora.'
        name = ADDITIONAL_PROVIDERS[toolkit][0]
        revision = status.get('connection_revision')
        if (status.get('state') != 'connected' or not isinstance(revision, str)
                or not re.fullmatch(r'[a-f0-9]{64}', revision)):
            return f'Não consegui confirmar uma conexão ativa para “{alias}” no {name}.'
        with self.store.authorized(context):
            now = self.store.clock()
            changed = self.store.db.execute('''
                UPDATE wa_additional_disconnect SET toolkit=?,alias=?,connection_revision=?,expires=?
                WHERE scope=? AND person=? AND chat=? AND epoch=? AND event_key=? AND expires>?
            ''', (toolkit, alias, revision, now + ADDITIONAL_DISCONNECT_SECONDS, *self.additional_disconnect_scope(context),
                  context['epoch'], context['event_key'], now)).rowcount
        if not changed:
            return f'Peça a desconexão da conta do {name} novamente para confirmar.'
        return (f'A conta {self.additional_disconnect_label(toolkit, alias)} está conectada. '
                'Responda “Confirmo” em até 5 minutos para desconectar.')

    def confirm_additional_disconnect(self, context):
        context['privacy']['dm_only'] = True
        missing = 'Não há uma desconexão pendente. Peça novamente para desconectar a conta.'
        with self.store.authorized(context):
            pending = self.store.db.execute('''
                DELETE FROM wa_additional_disconnect
                WHERE scope=? AND person=? AND chat=?
                RETURNING toolkit,alias,connection_revision,expires,epoch
            ''', self.additional_disconnect_scope(context)).fetchone()
        if (not pending or pending['alias'] is None or pending['epoch'] != context['epoch']
                or pending['expires'] <= self.store.clock()):
            return missing
        # Rows written before the toolkit column existed were always Google Super.
        toolkit = pending['toolkit'] or 'googlesuper'
        if toolkit not in ADDITIONAL_PROVIDERS:
            return missing
        alias, revision, expires = pending['alias'], pending['connection_revision'], pending['expires']
        name = ADDITIONAL_PROVIDERS[toolkit][0]
        try:
            status = self.additional_disconnect_status(context, toolkit, alias)
            if status.get('state') != 'connected' or status.get('connection_revision') != revision:
                return ADDITIONAL_DISCONNECT_CHANGED
            with self.store.authorized(context):
                if self.store.clock() >= expires:
                    return missing
                result = self.shared_tool_request('whatsapp_oauth', context, action='disconnect_account',
                    toolkit=toolkit, alias=alias, expected_connection_revision=revision,
                    idempotency_key=str(uuid5(NAMESPACE_URL, self.store.key + ':oauth:' + context['event_key'])))
        except BrokerError as exc:
            if exc.code == 'integration_connection_changed':
                return ADDITIONAL_DISCONNECT_CHANGED
            return f'Não consegui confirmar a desconexão no {name}. Peça o status da conta antes de tentar novamente.'
        if result.get('toolkit') == toolkit and result.get('alias') == alias and result.get('state') == 'disabled':
            return f'A conta {self.additional_disconnect_label(toolkit, alias)} foi desconectada.'
        return f'O {name} ainda não confirmou a desconexão da conta.'

    def integration_reply_scope(self, context):
        context['privacy']['origin_only' if context['is_group'] else 'dm_only'] = True

    def send_crm_workbook(self, context):
        self.integration_reply_scope(context)
        try:
            result = self.shared_tool_request(CRM_WORKBOOK_OPERATION, context)
            if (result.get('filename') != CRM_WORKBOOK_FILENAME or type(result.get('card_count')) is not int
                    or type(result.get('stage_count')) is not int):
                raise BrokerError('integration_response_invalid', 503)
            payload = base64.b64decode(result['base64'], validate=True)
        except (BrokerError, OSError, ValueError, TypeError, KeyError):
            return 'Não consegui confirmar a leitura completa do CRM Comercial 2 agora. Confira a conexão do ClickUp ou tente novamente daqui a pouco.'
        try:
            self.deliver_document(context, payload, CRM_WORKBOOK_FILENAME)
        except (BrokerError, OSError):
            return ('A leitura do CRM Comercial 2 terminou, mas o WhatsApp não confirmou a entrega do Excel. '
                    'Confira se o arquivo apareceu nesta conversa antes de pedir outro envio.')
        return (f'Excel do CRM Comercial 2 enviado com {result["card_count"]} oportunidades em '
                f'{result["stage_count"]} etapas. A aba Resumo traz os totais e as demais abas mostram os cards de cada etapa.')

    def shared_tool_request(self, operation, context, **kwargs):
        actor = context['person_id']
        if operation in OAUTH_NOTICE_OPERATIONS and not self.oauth_notice_access(context):
            raise PublicAccessDenied('access_denied')
        if not self.private_agent_access(context):
            if operation not in GROUP_INTEGRATION_OPERATIONS or not self.group_agent_access(context):
                raise PublicAccessDenied('access_denied')
            if kwargs.get('tool_name') in PRIVATE_CLICKUP_READ_TOOLS:
                raise PublicAccessDenied('access_denied')
            if operation in CLICKUP_WRITE_OPERATIONS:
                # Codes and pending proposals belong to the chat that created them.
                actor = str(uuid5(NAMESPACE_URL, ':'.join((*self.store.scope, actor, context['chat_id']))))
        tool_name = kwargs.get('tool_name')
        arguments = kwargs.get('arguments')
        agenda_read_allowed = (self.store.scope[0] == GUSTAVO_ORG and self.store.scope[2] == 'default'
                               and actor == self.agenda_read_pilot_person and context.get('is_group') is False
                               and 'native_cron' in context and context['role'] == 'admin')
        if tool_name == GUSTAVO_AGENDA_TOOL and not agenda_read_allowed:
            raise BrokerError('policy_access_denied', 403)
        additional = self.additional_account_access(context)
        if operation == ACTIVE_INTEGRATIONS_OPERATION:
            if not additional:
                raise PublicAccessDenied('access_denied')
            if kwargs:
                raise BrokerError('invalid_change', 400)
        has_alias = isinstance(arguments, dict) and 'account_alias' in arguments
        if operation == 'whatsapp_google_write_execute' and has_alias:
            raise BrokerError('policy_access_denied', 403)
        if (operation == 'whatsapp_oauth' and kwargs.get('action') in ADDITIONAL_ACTIONS
                or isinstance(tool_name, str) and tool_name.startswith('google_super_')
                or has_alias) and not additional:
            raise BrokerError('policy_access_denied', 403)
        if operation == 'whatsapp_agent_read_tools':
            if additional:
                kwargs['additional_accounts'] = True
            else:
                kwargs.pop('additional_accounts', None)
                if kwargs.get('preferred_toolkit') == 'googlesuper':
                    kwargs.pop('preferred_toolkit')
        response = self.shared_integrations.request(
            operation, *self.store.scope[:2], profile_id=self.store.scope[2],
            actor_id=actor, **kwargs)
        if operation == 'whatsapp_agent_read_tools' and isinstance(response, dict):
            raw_tools = response.get('tools')
            tools = [tool for tool in (raw_tools if isinstance(raw_tools, list) else []) if isinstance(tool, str)
                     and (additional or tool not in GOOGLE_SUPER_READ_ACTIONS)
                     and (agenda_read_allowed or tool != GUSTAVO_AGENDA_TOOL)
                     and (not context['is_group'] or tool not in PRIVATE_CLICKUP_READ_TOOLS)]
            raw_account_tools = response.get('account_tools')
            response = dict(response, tools=tools)
            response.pop('account_tools', None)
            if additional and isinstance(raw_account_tools, list):
                account_tools = [tool for tool in raw_account_tools if isinstance(tool, str)
                                 and tool in CONNECTED_READ_ACTIONS and tool not in GOOGLE_SUPER_READ_ACTIONS
                                 and tool != GUSTAVO_AGENDA_TOOL]
                if account_tools:
                    response['account_tools'] = list(dict.fromkeys(account_tools))
                    response['tools'] = list(dict.fromkeys([*tools, *account_tools]))
        return response

    def reply_to_active_integrations(self, context):
        context['privacy']['dm_only'] = True
        try:
            result = self.shared_tool_request(ACTIVE_INTEGRATIONS_OPERATION, context)
        except (BrokerError, OSError):
            result = None
        return self.active_integrations_reply(result)

    @staticmethod
    def active_integrations_reply(result):
        rows = result.get('integrations') if isinstance(result, dict) else None
        if not isinstance(rows, list):
            return 'Não consegui verificar as integrações ativas agora.'
        complete = result.get('complete') is True
        lines = []
        for row in rows:
            if (not isinstance(row, dict) or not toolkit_id(row.get('toolkit'))
                    or not isinstance(row.get('primary'), bool) or not isinstance(row.get('aliases'), list)):
                complete = False
                continue
            aliases = [inventory_alias(value) for value in row['aliases']]
            complete = complete and None not in aliases
            aliases = list(dict.fromkeys(alias for alias in aliases if alias))
            accounts = ['conta principal'] if row['primary'] else []
            if aliases:
                label = 'conta adicional' if len(aliases) == 1 else 'contas adicionais'
                accounts.append(label + ' ' + ', '.join(f'“{alias}”' for alias in aliases))
            if accounts:
                name = inventory_name(row['toolkit'], row.get('name'))
                lines.append(f'• {name} · {" · ".join(accounts)}')
        if lines:
            heading = '*Integrações ativas*' if complete else '*Integrações ativas (lista parcial)*'
            return '\n'.join([heading, *lines])
        if complete:
            return 'Nenhuma integração ativa encontrada.'
        return 'A consulta ficou incompleta. Não consegui confirmar nenhuma integração ativa agora.'

    def reply_to_additional_oauth_request(self, action, toolkit, alias, context):
        context['privacy']['dm_only'] = True
        if not self.additional_account_access(context):
            return 'Os comandos de contas adicionais estão disponíveis no WhatsApp privado do operador autorizado.'
        if not toolkit:
            return 'Informe uma ferramenta por vez, como em “Listar contas do Google Super”.'
        name = ADDITIONAL_PROVIDERS.get(toolkit, (toolkit,))[0]
        if not alias and action != 'list_accounts':
            if action == 'add':
                return ('Informe um apelido curto, como “trabalho”, usando letras sem acento, números, hífen ou sublinhado. '
                        f'Para conectar, diga “Adicionar outra conta do {name} com apelido trabalho”.')
            return f'Informe o apelido da conta. Para ver os apelidos cadastrados, diga “Listar contas do {name}”.'
        if action == 'ask_disconnect_account':
            return f'Para remover essa conexão, envie “Confirmo desconectar a conta {alias} do {name}”.'
        options = {'alias': alias} if alias else {}
        if action in ('add', 'disconnect_account'):
            options['idempotency_key'] = str(uuid5(NAMESPACE_URL, self.store.key + ':oauth:' + context['event_key']))
        try:
            result = self.shared_tool_request('whatsapp_oauth', context, action=action, toolkit=toolkit, **options)
        except BrokerError as exc:
            return {
                'pending_command': 'Já há uma solicitação em andamento. Aguarde e verifique o status da conta pelo apelido.',
                'integration_unsupported': f'{name} precisa de uma configuração de autenticação para contas adicionais.',
                'integration_limit': 'O limite de contas adicionais foi atingido.',
                'integration_setup_required': 'O catálogo do Composio precisa ser configurado no painel de Integrações.',
                'policy_access_denied': 'Os comandos de contas adicionais estão disponíveis no WhatsApp privado do operador autorizado.',
            }.get(exc.code, 'A Composio ainda não confirmou a solicitação. Peça o status da conta em instantes.')
        return self.additional_oauth_reply(action, toolkit, alias, result,
                                           notify=self.oauth_notice_access(context))

    @staticmethod
    def additional_oauth_reply(action, toolkit, alias, result, *, notify=False):
        state = result.get('state')
        if state == 'toolkit_not_found':
            return 'Não encontrei a ferramenta no catálogo do Composio. Diga o nome completo.'
        if state == 'choose_toolkit':
            choices = [f"{item['name']} · {item['id']}" for item in result.get('choices', [])[:5]
                       if isinstance(item, dict) and toolkit_id(item.get('id')) and isinstance(item.get('name'), str)]
            return 'Qual ferramenta você quer usar? Repita o pedido com o identificador.\n\n' + '\n'.join(choices)
        returned_toolkit = result.get('toolkit')
        if not toolkit_id(returned_toolkit) or toolkit in ADDITIONAL_PROVIDERS and toolkit != returned_toolkit:
            return 'Não consegui verificar qual ferramenta corresponde à solicitação.'
        name = ADDITIONAL_PROVIDERS.get(returned_toolkit, (result.get('name'),))[0]
        if not isinstance(name, str) or not 1 <= len(name) <= 120 or not name.isprintable():
            return 'Não consegui verificar qual ferramenta corresponde à solicitação.'
        if action == 'list_accounts' and state == 'accounts':
            labels = {'registered': 'cadastrada', 'disabled': 'desativada'}
            rows = result.get('accounts')
            if not isinstance(rows, list):
                return f'A Composio ainda não confirmou a lista de contas de {name}.'
            accounts = []
            for item in rows:
                if not isinstance(item, dict):
                    continue
                item_alias, item_state = item.get('alias'), item.get('state')
                if item_alias and account_alias(item_alias) == item_alias and item_state in ('registered', 'disabled'):
                    accounts.append(f'• {item_alias} ({labels[item_state]})')
            if accounts:
                return f'Contas adicionais de {name}\n\n' + '\n'.join(accounts)
            return f'Nenhuma conta adicional de {name} foi cadastrada.'
        if alias is None or result.get('alias') != alias:
            return 'Não consegui verificar qual conta corresponde à solicitação.'
        if state == 'connecting':
            status = f'Status da conta {alias} do {name}'
            notice = 'Assim que a conexão for confirmada, aviso por aqui.'
            if action == 'add' and (url := hosted_url(result.get('connect_url'))):
                next_step = notice if notify else f'Depois, envie “{status}”.'
                return (f'No link da Composio, autorize a conta que você quer chamar de “{alias}” para {name}. '
                        f'{next_step}\n\n{url}')
            next_step = notice if notify else f'Depois de concluir, envie “{status}”.'
            return f'A autorização de “{alias}” para {name} está pendente. {next_step}'
        if state == 'connected':
            return f'Autorização de “{alias}” para {name} confirmada.'
        if state == 'disabled':
            return f'A conexão de “{alias}” no {name} está desativada no Steve.'
        if state == 'not_found':
            return f'Não encontrei a conta adicional “{alias}” no {name}.'
        if state == 'expired':
            return (f'A autorização de “{alias}” para {name} expirou. '
                    f'Para renovar, diga “Adicionar outra conta do {name} com apelido {alias}”.')
        return f'A Composio ainda não confirmou o status da conta “{alias}” no {name}.'

    def reply_to_oauth_request(self, action, toolkit, context):
        context['privacy']['dm_only'] = True
        name = OAUTH_PROVIDERS.get(toolkit, (toolkit, None))[0]
        decision = self.store.current(context)
        if action not in ('status', 'ask_status') and (not decision or decision['role'] not in ('admin', 'operator')):
            return 'Um administrador ou operador deste Steve pode iniciar ou trocar essa conexão no WhatsApp privado.'
        if action == 'ask_status':
            return 'Qual conexão você quer verificar? Pode dizer “Já autorizei” seguido do nome da ferramenta.'
        if action in ('link', 'ask_disconnect') and not name:
            verb = 'conectar' if action == 'link' else 'desconectar'
            return f'Qual ferramenta você quer {verb}? Diga o nome dela para eu consultar no catálogo do Composio.'
        if action == 'ask_disconnect':
            return (f'Para trocar ou remover a conta de {name} usada pelo Steve, envie '
                    f'“Confirmo desconectar {name}”.')
        options = {}
        if action != 'status':
            options['idempotency_key'] = str(uuid5(NAMESPACE_URL, self.store.key + ':oauth:' + context['event_key']))
        try:
            result = self.shared_tool_request('whatsapp_oauth', context, action=action, toolkit=toolkit, **options)
        except BrokerError as exc:
            return {
                'pending_command': 'Já há uma solicitação em andamento. Aguarde e peça para eu verificar a conexão.',
                'integration_revocation_unsupported': 'O serviço recusou a desconexão desta conta. O acesso anterior ainda precisa ser removido.',
                'integration_unsupported': f'{name} precisa de uma configuração de autenticação no painel de Integrações.',
                'integration_connection_owned': 'Quem iniciou essa conexão pode renovar ou desconectar pelo próprio chat.',
                'integration_setup_required': 'A conexão do Steve com o catálogo do Composio precisa ser configurada no painel de Integrações.',
            }.get(exc.code, 'Não consegui confirmar a solicitação com a Composio. Peça para eu verificar a conexão em instantes.')
        state = result.get('state')
        returned_toolkit = result.get('toolkit')
        if state == 'provider_required':
            return 'Qual ferramenta você acabou de autorizar? Diga o nome dela para eu verificar.'
        if state == 'toolkit_not_found':
            return 'Não encontrei a ferramenta no catálogo do Composio. Pode me dizer o nome completo?'
        if state == 'choose_toolkit':
            choices = [f"{item['name']} · {item['id']}" for item in result.get('choices', [])[:5]
                       if isinstance(item, dict) and toolkit_id(item.get('id')) and isinstance(item.get('name'), str)]
            return 'Por qual ferramenta você quer seguir? Envie o identificador junto do pedido.\n\n' + '\n'.join(choices)
        if not toolkit_id(returned_toolkit) or toolkit in OAUTH_PROVIDERS and returned_toolkit != toolkit:
            return 'Não consegui verificar qual ferramenta corresponde à solicitação.'
        name = OAUTH_PROVIDERS.get(returned_toolkit, (result.get('name'), None))[0]
        if not isinstance(name, str) or not 1 <= len(name) <= 120 or not name.isprintable():
            return 'Não consegui verificar qual ferramenta corresponde à solicitação.'
        if action == 'disconnect' and state == 'disconnected':
            return f'Desconectei {name}. Para autorizar sua conta, diga “Quero conectar {name}”.'
        if state == 'connected':
            return f'Confirmei que {name} está conectado ao Steve.'
        if action == 'link' and state == 'connecting':
            url = hosted_url(result.get('connect_url'))
            if url:
                return (f'Abra o link da Composio e autorize sua conta de {name}. '
                        'Depois volte aqui e diga “Já autorizei”.\n\n' + url)
        if state == 'unsupported':
            return f'{name} precisa de uma configuração de autenticação no painel de Integrações.'
        if state == 'connecting':
            return f'A autorização de {name} ainda está pendente. Depois de concluir, diga “Já autorizei {name}”.'
        if state in ('disconnected', 'expired'):
            state_label = 'com autorização expirada' if state == 'expired' else 'desconectado'
            return f'{name} está {state_label}. Diga “Quero conectar {name}” para receber o link.'
        return f'A Composio ainda não confirmou a conexão de {name}. Peça para eu verificar novamente.'

    @staticmethod
    def clickup_task_schedule(task):
        fields = []
        if 'due_date' in task:
            due = datetime.fromisoformat(task['due_date'])
            date = due.strftime('%d/%m/%Y' if due.tzinfo is None else '%d/%m/%Y às %H:%M %z')
            fields.append(f'Prazo {date}.')
        if 'priority' in task:
            priority = ('urgente', 'alta', 'normal', 'baixa')[task['priority'] - 1]
            fields.append(f'Prioridade {priority}.')
        return ' '.join(fields)

    def confirm_clickup_task(self, context, code, *, list_name=None):
        self.integration_reply_scope(context)
        try:
            result = self.shared_tool_request('whatsapp_clickup_confirm_task', context, epoch=context['epoch'], code=code)
        except BrokerError as exc:
            if context.get('clickup_task_update_requested'):
                return {
                    'clickup_write_unconfirmed': 'O ClickUp ainda não confirmou a edição. Confira a tarefa antes de repetir.',
                    'clickup_task_rejected': 'O ClickUp recusou a edição. Confira os campos e sua permissão na tarefa.',
                    'clickup_description_unavailable': 'Não consegui ler a descrição atual. A tarefa não foi alterada.',
                    'clickup_description_changed': 'Confira o trecho exato na descrição atual antes de pedir a edição novamente.',
                    'integration_authorization_required': 'A conta conectada precisa de permissão para editar essa tarefa.',
                }.get(exc.code, 'Não consegui confirmar a edição no ClickUp. Confira a tarefa antes de tentar de novo.')
            return {
                'clickup_proposal_unavailable': 'O pedido anterior venceu ou a conexão mudou. Peça a criação novamente.',
                'clickup_write_unconfirmed': 'O ClickUp ainda não confirmou o resultado. Confira a lista antes de pedir outra criação.',
                'integration_authorization_required': 'A conta conectada precisa de autorização para criar tarefas nessa lista.',
                'clickup_write_denied': 'A conta conectada não tem permissão para criar tarefas nessa lista.',
                'clickup_task_rejected': 'O ClickUp recusou a criação. Confira os campos obrigatórios e o acesso à lista.',
                'integration_not_connected': 'A conexão do ClickUp saiu do ar. Reconecte a conta no Doers.',
            }.get(exc.code, 'Não consegui confirmar a criação no ClickUp. Confira a lista antes de tentar de novo.')
        if result.get('updated_fields'):
            return f'Atualizei “{result["name"]}” no ClickUp.\n{result["url"]}'
        destination = f' na lista “{list_name}”' if list_name else ''
        schedule = self.clickup_task_schedule(result)
        details = f' {schedule}' if schedule else ''
        return f'Criei “{result["name"]}”{destination} no ClickUp.{details}\n{result["url"]}'

    def create_clickup_in_default_list(self, context):
        title = context['clickup_default_title']
        try:
            self.action('clickup_prepare_task', {'name': title}, context)
        except BrokerError as exc:
            return {
                'clickup_list_ambiguous': f'Encontrei mais de uma lista no ClickUp. Em qual devo criar “{title}”?',
                'clickup_no_active_lists': 'O ClickUp não retornou nenhuma lista ativa na conta conectada.',
                'integration_authorization_required': 'A conta conectada precisa de autorização para acessar as listas.',
            }.get(exc.code, f'Não consegui verificar a lista do ClickUp para criar “{title}”.')
        proposal = context['turn_state']['clickup_task']
        return self.confirm_clickup_task(context, proposal['code'], list_name=proposal['list_name'])

    def task_projection(self, item):
        result = {key: item.get(key) for key in ('id', 'title', 'description', 'status', 'due_at', 'outcome', 'revision')}
        try:
            # Render only the selected task's text. Attachment IDs, URL attrs,
            # private conversation links and surrounding catalogs never cross.
            result['briefing'] = plain_text(item.get('document'))[:8000]
            result['expected_delivery'] = text(item.get('expected_delivery') or '', 8000)
        except Exception:
            raise BrokerError('policy_resources_unavailable', 503) from None
        return result

    def get_task(self, task_id, context, action='get_task'):
        uid(task_id)
        with self.store.authorized(context, action, task_id):
            data = self.work('office_work_get', context['person_id'], work_id=task_id)
            rows = data.get('work_items', [])
            if len(rows) != 1 or rows[0].get('id') != task_id: raise BrokerError('not_found', 404)
            context['resources_used'].add(task_id)
            return self.task_projection(rows[0])

    def action(self, name, args, context):
        if not self.authorize('action', context): raise PublicAccessDenied('access_denied')
        if self.store.scope[0] == GUSTAVO_ORG and name in DOERS_TASK_ACTIONS:
            raise PublicAccessDenied('access_denied')
        if name == FILE_TOOL:
            if name not in context['capabilities'] or context.get('admin_mode'):
                raise PublicAccessDenied('access_denied')
            try:
                filename, data = decode_content(args)
            except ValueError:
                return {'error': 'Confira o nome e o conteúdo do arquivo.'}
            attempts = context['turn_state'].setdefault('file_attempts', {})
            key = (filename, hashlib.sha256(data).digest())
            if key not in attempts:
                attempts[key] = {'error': 'Não pude confirmar o envio deste arquivo.'}
                self.deliver_document(context, data, filename)
                attempts[key] = {'enviado': True, 'arquivo': filename}
            return attempts[key]
        if name == REMINDER_TOOL:
            if not (context.get('is_group') and REMINDER_TOOL in context['capabilities']):
                raise PublicAccessDenied('access_denied')
            reminder = args.get('message') if isinstance(args, dict) else None
            if not isinstance(reminder, str) or ' '.join(reminder.casefold().split()) not in context['reminder_request']:
                return {'error': 'Use o trecho literal da ação pedida na mensagem atual.'}
            context['privacy']['origin_only'] = True
            return self.schedule_reminder(context, context['event_key'], args)
        if name in ('clickup_prepare_task', CLICKUP_UPDATE_TOOL):
            editing = name == CLICKUP_UPDATE_TOOL
            requested = 'clickup_task_update_requested' if editing else 'clickup_task_requested'
            if (not context.get(requested) or name not in context['capabilities']
                    or not (self.private_agent_access(context) or self.group_agent_access(context))):
                raise PublicAccessDenied('access_denied')
            targets = context.get('clickup_update_targets', ())
            if editing and targets and targets != (args['task_id'],):
                return {'error': 'Use o ID exato do link da tarefa neste pedido.'}
            if not editing and context.get('clickup_default_list_id'):
                args = {**args, 'list_id': context['clickup_default_list_id']}
            self.integration_reply_scope(context)
            if 'clickup_task' not in context['turn_state']:
                try:
                    proposal = self.shared_tool_request(
                        'whatsapp_clickup_prepare_task', context, epoch=context['epoch'], arguments=args)
                    context['turn_state']['clickup_task'] = {**proposal, **{
                        key: args[key] for key in ('due_date', 'priority') if key in args
                    }}
                except BrokerError as exc:
                    if editing and exc.code in ('clickup_task_rejected', 'clickup_task_archived'):
                        return {'error': 'Não consegui localizar uma tarefa ativa com esse ID no ClickUp. Confira o link.'}
                    raise
            return {'destino_validado': True}
        if name in GOOGLE_WRITE_ACTIONS:
            if (name not in context['capabilities']
                    or not (self.private_agent_access(context) or self.group_agent_access(context))
                    or context.get('google_write_toolkit') != GOOGLE_WRITE_ACTIONS[name].toolkit):
                raise PublicAccessDenied('access_denied')
            self.integration_reply_scope(context)
            turn = context['turn_state']
            if turn.get('google_write_uncertain'):
                return {'error': 'Confira o resultado da última ação no Google antes de tentar novamente.'}
            if name == GMAIL_SEND_TOOL:
                addresses = {address.casefold() for field in ('to', 'cc', 'bcc') for address in args.get(field, [])}
                if not addresses or not addresses <= context.get('gmail_recipients', frozenset()):
                    return {'error': 'Peça o endereço de cada destinatário diretamente nesta conversa.'}
            # An email has one submission per inbound request, even when the model retries with changed arguments.
            parts = [context['event_key'], name] if name == GMAIL_SEND_TOOL else [context['event_key'], name, args]
            raw = json.dumps(parts, sort_keys=True, allow_nan=False)
            operation_id = hashlib.sha256(raw.encode()).hexdigest()
            try:
                receipt = self.shared_tool_request('whatsapp_google_write_execute', context,
                    tool_name=name, arguments=args, operation_id=operation_id)
                if name == GMAIL_SEND_TOOL:
                    turn['gmail_receipt'] = receipt
                return receipt
            except BrokerError as exc:
                if exc.code == 'google_write_unconfirmed':
                    turn['google_write_uncertain'] = True
                    if name == GMAIL_SEND_TOOL:
                        turn['gmail_send_uncertain'] = True
                return {'error': {
                    'google_write_unconfirmed': 'O Google ainda não confirmou o resultado. Confira antes de repetir.',
                    'google_write_permission_required': 'A conta conectada precisa autorizar alterações neste serviço.',
                    'integration_authorization_required': 'O Google recusou a autorização para esta ação.',
                    'integration_not_connected': 'A integração precisa ser conectada no Doers.',
                    'invalid_change': 'Confira os dados solicitados para esta alteração.',
                    'gmail_send_rejected': 'O Gmail recusou o envio. Confira os destinatários e tente novamente.',
                }.get(exc.code, 'O Google não confirmou a alteração.'), 'code': exc.code}
        if context.get('agent_access') is True and (name in CONNECTED_READ_ACTIONS or name == 'read_agent_knowledge'):
            if name not in context['capabilities']:
                raise PublicAccessDenied('access_denied')
            if name == 'read_agent_knowledge':
                if not self.private_agent_access(context):
                    raise PublicAccessDenied('access_denied')
                self.integration_reply_scope(context)
                entries = self.knowledge()['entries']
                documented = '\n\n'.join(entry['text'] for entry in entries)
                start = args.get('offset', 0)
                end = start + 8000
                return {'text': documented[start:end], 'next_offset': end if end < len(documented) else None}
            self.integration_reply_scope(context)
            return self.shared_tool_request('whatsapp_agent_read_execute', context, tool_name=name, arguments=args)
        if name == CALENDAR_TOOL:
            actor = self.calendar_actor(context)
            if not actor or CALENDAR_TOOL not in context['capabilities']:
                raise PublicAccessDenied('access_denied')
            context['privacy']['dm_only'] = True
            return self.calendar.events(actor, args)
        if (self.store.dm_only(context) or self.store.origin_only(context)) and name in ('create_task', 'update_task', 'send_message'):
            # Private results stay in the originating reply and cannot feed a
            # different tool that writes to a shared surface.
            raise BrokerError('policy_access_denied', 403)
        admin_mode = context.get('admin_mode') is True
        if (name in ADMIN_ACTIONS) != admin_mode:
            raise BrokerError('policy_access_denied', 403)
        if name in ADMIN_ACTIONS and (context['is_group'] or context['role'] != 'admin' or context['resources_used']):
            raise BrokerError('policy_access_denied', 403)
        if name == 'list_people':
            with self.store.authorized(context, name):
                query = text(args.get('query', ''), 160).casefold()
                offset = args.get('offset', 0)
                if type(offset) is not int or not 0 <= offset <= 1000: raise BrokerError('invalid_change', 400)
                people = [row for row in self.store.manageable_people(context)
                          if not query or query in row['name'].casefold() or query == row['person_id']]
                _, policy = self.store.state()
                admin = next(row for row in policy['people'] if row['person_id'] == context['person_id'])
                # The isolated administrative model needs opaque grant IDs, not
                # task text or group names. Use only durable grants: created
                # task access expires on the policy save and cannot be delegated.
                delegation = {key: admin[key] for key in
                              ('resources', 'destinations', 'can_create_tasks', 'can_update_tasks', 'can_send')}
                delegation['roles'] = ['visitor', 'member', 'operator']
                result = dict(delegation=delegation, people=[], next_offset=None)
                for row in people[offset:offset + 40]:
                    candidate = dict(result, people=result['people'] + [row],
                                     next_offset=offset + len(result['people']) + 1)
                    if len(json.dumps(candidate, ensure_ascii=False).encode('utf-8')) >= 14000: break
                    result['people'].append(row)
                result['next_offset'] = offset + len(result['people']) if offset + len(result['people']) < len(people) else None
                return result
        if name == 'set_person_access':
            with self.store.authorized(context, name):
                key = str(uuid5(NAMESPACE_URL, self.store.key + ':access:' + context['event_key'] + ':' + context['tool_call_id']))
                fresh = self.store.delegate(context, args, key, {row['id'] for row in self.resource_catalog()})
                acknowledgement = dict(fresh, event_key=context['event_key'], resources_used=set(), turn_state={},
                                       admin_mode=True, privacy={'dm_only': True})
            raise DelegationApplied(acknowledgement)
        if name == 'list_destinations':
            return self.store.destinations(context, context['resources_used'])
        if name == 'list_tasks':
            with self.store.authorized(context, name) as decision:
                return [self.get_task(task, context, name) for task in decision['resources'][:100]]
        if name == 'get_task': return self.get_task(args['task_id'], context)
        if name in ('create_task', 'update_task'):
            target = args.get('task_id') if name == 'update_task' else None
            with self.store.authorized(context, name, target):
                self.store.write_flow(context, target)
                body = {key: args[key] for key in ('title', 'description', 'status') if key in args}
                if 'title' in body: text(body['title'], 160, False)
                if 'description' in body: text(body['description'], 8000)
                body['idempotency_key'] = str(uuid5(NAMESPACE_URL,
                    self.store.key + ':' + context['event_key'] + ':' + context['tool_call_id']))
                if target:
                    current = self.get_task(target, context, name)
                    body['expected_revision'] = current['revision']
                    result = self.work('office_work_update', context['person_id'], work_id=target, body=body)
                else:
                    body['assignee_profile_id'] = self.store.scope[2]
                    result = self.work('office_work_create', context['person_id'], body=body)
                saved = result.get('item')
                if not isinstance(saved, dict): raise BrokerError('policy_resources_unavailable', 503)
                if not target:
                    self.store.created(context, saved['id'])
                    # Capabilities used for later calls remain controller-owned.
                    context['capabilities'][:] = self.store.current(context)['capabilities']
                context['resources_used'].add(saved['id'])
                return self.task_projection(saved)
        if name == 'send_message':
            turn = context.setdefault('turn_state', {})
            if turn.get('destination_choice_required'):
                return dict(error='Aguarde a escolha explícita da pessoa em uma nova mensagem antes de enviar.')
            try:
                target = self.store.target(context, args['destination'], context['resources_used'])
            except BrokerError as exc:
                if exc.code != 'policy_destination_ambiguous': raise
                turn['destination_choice_required'] = True
                query = text(args['destination'], 160, False).casefold()
                candidates = [row for row in self.store.destinations(context, context['resources_used'])
                              if query in (row['name'].casefold(), row['alias'].casefold(), row['id'])]
                return dict(error='Há mais de um grupo com esse nome. Peça à pessoa para escolher um destino antes de enviar.',
                            candidates=candidates)
            self.deliver(context, target, text(args['text'], 12000, False), resources=context['resources_used'])
            return dict(sent=True)
        raise BrokerError('policy_access_denied', 403)

    def handle_routine(self, message, context):
        cancel = ROUTINE_CANCEL.fullmatch(message)
        create = ROUTINE_CREATE.match(message)
        if not (create or cancel):
            return None
        context['privacy']['dm_only'] = True
        person, chat = context['person_id'], context['chat_id']
        with self.store.authorized(context):
            if cancel:
                self.store.db.execute('DELETE FROM wa_dm_routines WHERE scope=? AND person=? AND chat=?',
                                      (self.store.key, person, chat))
                return 'Cancelei suas rotinas de mensagem neste WhatsApp.'
            time = re.search(r'\b(?:às|as) (\d{1,2})(?:h(\d{2})?|:(\d{2}))\b', message, re.IGNORECASE)
            quoted = re.search(r'["“]([^"”\n]{1,500})["”]', message)
            weekdays = bool(re.search(r'dias úteis|segunda a sexta', message, re.IGNORECASE))
            daily = bool(re.search(r'todo dia|diári[oa]|diariamente', message, re.IGNORECASE))
            if not time or not quoted or not (weekdays or daily):
                return ('Para agendar uma mensagem neste privado, diga o horário, a frequência e o texto. '
                        'Exemplo: Agende uma rotina às 9h em dias úteis com “O que temos pra hoje?”.')
            hour, minute = int(time[1]), int(time[2] or time[3] or 0)
            if hour > 23 or minute > 59:
                return 'Informe um horário válido no formato 9h ou 9h30.'
            zone = ZoneInfo('America/Sao_Paulo')
            now = datetime.fromtimestamp(self.store.clock(), zone)
            next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            while next_run <= now or (weekdays and next_run.weekday() >= 5):
                next_run += timedelta(days=1)
            self.store.db.execute('INSERT OR IGNORE INTO wa_dm_routines VALUES(?,?,?,?,?,?,?,?)',
                                  (self.store.key, person, chat, quoted[1], hour, minute, weekdays, next_run.timestamp()))
        frequency = 'de segunda a sexta' if weekdays else 'todos os dias'
        return (f'Rotina ativa {frequency} às {hour:02d}:{minute:02d}, horário de Brasília. '
                f'Primeira mensagem em {next_run:%d/%m às %H:%M}. Para parar, diga “Cancele as rotinas”.')

    def send_due_routines(self):
        if not self.runtime_ready():
            return
        now = self.store.clock()
        with self.store.lock:
            due = self.store.db.execute('SELECT rowid,* FROM wa_dm_routines '
                'WHERE scope=? AND next_run<=? ORDER BY next_run LIMIT 20', (self.store.key, now)).fetchall()
        for row in due:
            with self.store.lock:
                decision = self.store.decide(row['person'], row['chat'], False)
                if not decision or decision['role'] not in ('admin', 'operator'):
                    self.store.db.execute('DELETE FROM wa_dm_routines WHERE rowid=? AND next_run=?',
                                          (row['rowid'], row['next_run']))
                    continue
                local = datetime.fromtimestamp(row['next_run'], ZoneInfo('America/Sao_Paulo'))
                next_run = local + timedelta(days=1)
                while next_run.timestamp() <= now or (row['weekdays'] and next_run.weekday() >= 5):
                    next_run += timedelta(days=1)
                claimed = self.store.db.execute('UPDATE wa_dm_routines SET next_run=? WHERE rowid=? AND next_run=?',
                    (next_run.timestamp(), row['rowid'], row['next_run'])).rowcount
            if claimed and now - row['next_run'] < 900:
                try:
                    self.deliver(dict(decision, privacy={'dm_only': True}), row['chat'], row['message'])
                except (BrokerError, PublicAccessDenied, OSError):
                    pass

    def send_oauth_notices(self):
        if not self.runtime_ready() or not self.shared_integrations:
            return
        for person in self.oauth_notice_people:
            with self.store.lock:
                row = self.store.db.execute(
                    "SELECT jid FROM wa_directory WHERE scope=? AND kind='person' AND id=?",
                    (self.store.key, person)).fetchone()
                decision = self.store.decide(person, row['jid'], False) if row else None
            if not decision or not self.oauth_notice_access(decision):
                continue
            context = dict(decision, privacy={'dm_only': True})
            try:
                result = self.shared_tool_request('whatsapp_oauth_notice_rows', context)
            except (BrokerError, PublicAccessDenied, OSError):
                continue
            accounts = result.get('accounts') if isinstance(result, dict) else None
            if isinstance(accounts, list):
                for account in accounts[:OAUTH_NOTICE_LIMIT]:
                    self.send_oauth_notice(context, account)

    def send_oauth_notice(self, context, account):
        if not isinstance(account, dict):
            return
        toolkit, alias, notice_id = (account.get(key) for key in ('toolkit', 'alias', 'notice_id'))
        if (not toolkit_id(toolkit)
                or not isinstance(alias, str) or account_alias(alias) != alias
                or not isinstance(notice_id, str) or not OAUTH_NOTICE_ID.fullmatch(notice_id)):
            return
        claim = (self.store.key, context['person_id'], notice_id)
        with self.store.lock:
            if self.store.db.execute('SELECT 1 FROM wa_oauth_notices WHERE scope=? AND person=? AND notice_id=?',
                                     claim).fetchone():
                return
        expected = dict(toolkit=toolkit, alias=alias, notice_id=notice_id)
        try:
            status = self.shared_tool_request('whatsapp_oauth_notice_status', context, **expected)
            if not isinstance(status, dict) or any(status.get(key) != value for key, value in expected.items()):
                return
            state = status.get('state')
            if state not in ('connected', 'expired', 'disabled'):
                return
            connected = state == 'connected'
            if connected:
                # The bridge announces its process before the WhatsApp session reconnects.
                health = self.bridge('GET', '/health')
                if (not isinstance(health, dict) or health.get('status') != 'connected'
                        or health.get('authenticated', True) is not True):
                    return
            with self.store.lock:
                if not self.oauth_notice_access(context):
                    return
                # Keep the claim through a timeout, when delivery is unknown.
                recorded = self.store.db.execute("INSERT OR IGNORE INTO wa_oauth_notices VALUES(?,?,?,?)",
                                                 (*claim, 'claimed' if connected else state)).rowcount
            if recorded and connected:
                provider = ADDITIONAL_PROVIDERS.get(toolkit)
                content = f'Conta “{alias}” conectada.'
                if provider:
                    content = f'Conta “{alias}” do {provider[0]} conectada. Já posso usar essa conta nas consultas.'
                self.deliver(context, context['chat_id'], content)
                with self.store.lock:
                    self.store.db.execute("UPDATE wa_oauth_notices SET state='delivered' WHERE scope=? AND person=? AND notice_id=?",
                                          claim)
        except (BrokerError, PublicAccessDenied, OSError):
            return

    def deliver_document(self, context, payload_bytes, filename, *, resources=()):
        if (self.store.scope[0] != GUSTAVO_ORG or context.get('admin_mode')
                or not self.authorize('delivery', context)):
            raise PublicAccessDenied('access_denied')
        chat = context['chat_id']
        upload = MediaUpload(chat, payload_bytes, filename)
        token = self.store.ticket(context, chat, 'media', resources)
        result = self.bridge('POST', '/doers/media', upload, ticket=token)
        if (not isinstance(result, dict) or result.get('success') is not True
                or not isinstance(result.get('messageId'), str) or not result['messageId']):
            raise BrokerError('policy_delivery_unconfirmed', 503)
        return result

    def deliver(self, context, target, content, resources=(), kind='message', message_id=None):
        if not self.authorize('delivery', context): raise PublicAccessDenied('access_denied')
        token = self.store.ticket(context, target, kind, resources)
        if kind == 'message': result = self.bridge('POST', '/send', dict(chatId=target, message=content, doersTicket=token))
        elif kind == 'typing': result = self.bridge('POST', '/typing', dict(chatId=target, doersTicket=token))
        elif kind == 'reaction': result = self.bridge('POST', '/doers/reaction',
            dict(chatId=target, messageId=message_id, emoji='👀', doersTicket=token))
        else: raise BrokerError('invalid_change', 400)
        if not isinstance(result, dict) or result.get('success') is not True:
            raise BrokerError('policy_delivery_unconfirmed', 503)
        return result

    def transcribe_voice(self, context, message_id):
        target = context['chat_id']
        token = self.store.ticket(context, target, 'voice', message_id=message_id)
        try:
            audio = self.bridge('POST', '/doers/voice',
                                dict(chatId=target, messageId=message_id, doersTicket=token))
            if not isinstance(audio, bytes) or not 0 < len(audio) <= VOICE_BYTES:
                return ''
            if not self.authorize('transcription', context): raise PublicAccessDenied('access_denied')
            transcript = self.voice_transcriber(audio)
            return text(transcript[:12000], 12000) if isinstance(transcript, str) else ''
        except (BrokerError, OSError):
            return ''

    def process(self, item):
        # Only a current raw user DM can enter administration. Neither task
        # content, tool results nor previous history can select this mode.
        voice_note = item.get('voice_note', False)
        admin_mode = (not item['has_media'] and not voice_note and item['context']['role'] == 'admin' and not item['context']['is_group']
                      and item['text'].lstrip().casefold().startswith('acessos:'))
        context = dict(item['context'], event_key=item['event_key'], resources_used=set(), turn_state={},
                       admin_mode=admin_mode, privacy={'dm_only': admin_mode},
                       gustavo_defaults=self.store.scope[0] == GUSTAVO_ORG,
                       integration_scope=self.store.scope)
        context['capabilities'] = [name for name in context['capabilities'] if (name in ADMIN_ACTIONS) == admin_mode
                                   and not (context['gustavo_defaults'] and name in DOERS_TASK_ACTIONS)]
        outcome, claimed = 'failed', False
        try:
            with self.store.lock:
                changed = self.store.db.execute("UPDATE wa_inbox SET state='running' WHERE scope=? AND key=? AND state='queued'",
                    (self.store.key, item['event_key'])).rowcount
                if changed != 1: return
                claimed = True
                self.store.db.execute("UPDATE wa_events SET state='running' WHERE scope=? AND key=?",
                    (self.store.key, item['event_key']))
            if not self.authorize('admission', context):
                outcome = 'revoked'; return
            if item.get('connection_transcript') and not self.connection_pilot_access(context):
                outcome = 'revoked'; return
            group = context['group']
            if group and group['react']:
                try: self.deliver(context, context['chat_id'], '', kind='reaction', message_id=item['message_id'])
                except BrokerError: pass
            if not group or group['typing']:
                try: self.deliver(context, context['chat_id'], '', kind='typing')
                except BrokerError: pass
            message, answer = item['text'], None
            transcribed = bool(item.get('connection_transcript'))
            if voice_note and self.voice_transcriber is not None and not context['is_group']:
                if self.store.voice_allowed(context):
                    message = self.transcribe_voice(context, item['message_id'])
                    if not self.authorize('admission', context): raise PublicAccessDenied('access_denied')
                    transcribed = bool(message)
                    if not message:
                        answer = 'Não consegui transcrever esse áudio. Envie um áudio curto e claro ou mande o pedido por texto.'
                else:
                    answer = 'Áudios estão disponíveis no privado para contatos autorizados. Por aqui, você pode mandar o pedido por texto.'
            # Only the authenticated sender's caption can authorize a write.
            # A write-enabled turn must never receive the contents of the attachment.
            caption_task = bool(item.get('attachment') and context['gustavo_defaults']
                                and self.private_agent_access(context)
                                and clickup_request_context(item['text'].strip(), True).get('clickup_task_requested'))
            if answer is None and item.get('attachment') and not caption_task and self.private_agent_access(context):
                context['capabilities'] = []
                context['privacy']['dm_only'] = True
                try:
                    ticket = self.store.ticket(context, context['chat_id'], 'attachment', message_id=item['message_id'])
                    mime, data = self.bridge('POST', '/doers/attachment', dict(
                        chatId=context['chat_id'], messageId=item['message_id'], doersTicket=ticket))
                    if not self.authorize('attachment', context):
                        raise PublicAccessDenied('access_denied')
                    if mime in ('image/jpeg', 'image/png', 'image/webp'):
                        context['input_image'] = f'data:{mime};base64,' + base64.b64encode(data).decode('ascii')
                    elif mime in ('text/plain', 'text/csv'):
                        context['attachment_text'] = data.decode('utf-8-sig')[:20000]
                    else:
                        raise ValueError('unsupported attachment')
                    message = message or 'O que você consegue identificar neste anexo?'
                except (BrokerError, OSError, ValueError, TypeError):
                    answer = 'Não consegui abrir o anexo. Tente reenviar como imagem, TXT ou CSV.'
            if answer is None and item['has_media'] and not message:
                answer = 'Por enquanto, envie seu pedido por texto para eu ajudar por aqui.'
            private_agent = self.private_agent_access(context)
            group_agent = self.group_agent_access(context)
            if (answer is None and context['gustavo_defaults'] and (private_agent or group_agent)
                    and not item.get('attachment')
                    and requested_crm_workbook(item.get('addressed_request', message))):
                answer = self.send_crm_workbook(context)
            if answer is None and private_agent:
                if context['gustavo_defaults']:
                    with self.store.authorized(context) as decision:
                        _, policy = self.store.state()
                        registered_name = next(
                            (person['name'] for person in policy['people']
                             if person['person_id'] == decision['person_id']), '')
                    parts = registered_name.split()
                    if parts and re.fullmatch(r"[^\W\d_]+(?:['-][^\W\d_]+)*", parts[0]):
                        context['contact_first_name'] = parts[0]
                        context['recent_reply'] = self.store.has_recent_reply(context, GREETING_PAUSE_SECONDS)
                request = message.strip()
                if transcribed and self.connection_pilot_access(context):
                    if voice_connection_needs_clarification(request):
                        # An uncertain transcript must not infer a provider, alias, or primary-account intent.
                        self.clear_connection_clarification(context)
                        context['privacy']['dm_only'] = True
                        answer = CONNECTION_VOICE_CLARIFICATION
                    else:
                        connection = self.direct_oauth_request(request, context)
                        if connection and connection[0] not in ('link', 'add'):
                            connection = None
                        connection, answer = self.resolve_connection_request(request, context, connection)
                        if answer is None and connection:
                            answer = (self.reply_to_additional_oauth_request(*connection, context) if len(connection) == 3
                                      else self.reply_to_oauth_request(*connection, context))
                if item.get('connection_transcript') and answer is None:
                    context['privacy']['dm_only'] = True
                    answer = 'O pedido de conexão expirou ou mudou. Diga novamente qual ferramenta você quer conectar.'
                if not voice_note and not item['has_media']:
                    if active_integrations_request(request) and self.additional_account_access(context):
                        answer = self.reply_to_active_integrations(context)
                    name = context.get('contact_first_name')
                    greeting = GREETING.fullmatch(request)
                    if name and greeting:
                        opening = greeting[1].capitalize()
                        if opening == 'Ola':
                            opening = 'Olá'
                        answer = 'Tô aqui. Pode falar.' if context['recent_reply'] else f'{opening}, {name}!'
                    if answer is None and context['gustavo_defaults'] and context['role'] in ('admin', 'operator'):
                        answer = self.handle_routine(request, context)
                    oauth = self.direct_oauth_request(request, context) if answer is None else None
                    if answer is None:
                        oauth, answer = self.resolve_connection_request(request, context, oauth)
                    else:
                        self.clear_connection_clarification(context)
                    intent = item.get('additional_disconnect_intent')
                    short_confirmation = item.get('additional_disconnect_confirmation')
                    if answer is None and (intent or short_confirmation) and self.additional_account_access(context):
                        if short_confirmation:
                            answer = self.confirm_additional_disconnect(context)
                        else:
                            answer = self.prepare_additional_disconnect(context, intent)
                    if answer is None and oauth and len(oauth) == 3:
                        answer = self.reply_to_additional_oauth_request(*oauth, context)
                    elif answer is None and oauth:
                        answer = self.reply_to_oauth_request(*oauth, context)
                    confirm = re.fullmatch(r'confirmar tarefa ([a-f0-9]{8})', request, re.IGNORECASE)
                    if confirm:
                        answer = self.confirm_clickup_task(context, confirm[1].lower())
            if answer is None and (private_agent or group_agent):
                request = item.get('addressed_request', message).strip()
                context.update(clickup_request_context(request, context['gustavo_defaults']))
                if (private_agent and context['gustavo_defaults'] and context.get('clickup_task_requested')
                        and not CLICKUP_DESTINATION.search(request)):
                    context['clickup_default_list_id'] = GUSTAVO_PERSONAL_TASK_LIST
                if caption_task:
                    context['privacy']['dm_only'] = True
                    if CLICKUP_ATTACHMENT_DESTINATION.search(request):
                        context['clickup_confirm_destination'] = True
                        context['clickup_default_list_id'] = GUSTAVO_PERSONAL_TASK_LIST
                google_toolkit = None if caption_task else requested_toolkit(request)
                connector_write = (google_toolkit or context.get('clickup_task_requested')
                                   or context.get('clickup_task_update_requested'))
                if connector_write and self.additional_account_access(context) and additional_account_target(request):
                    answer = ADDITIONAL_ACCOUNT_READ_ONLY
                elif google_toolkit:
                    context['google_write_toolkit'] = google_toolkit
                    if google_toolkit == 'gmail':
                        context['gmail_recipients'] = mentioned_recipients(request)
                    if not re.search(r'\bclickup\b', request, re.IGNORECASE):
                        context.pop('clickup_task_requested', None)
                        context.pop('clickup_task_needs_title', None)
                        context.pop('clickup_task_update_requested', None)
            if answer is None and (not item.get('attachment') or caption_task):
                if private_agent or group_agent:
                    context['agent_access'] = True
                    if private_agent:
                        context['direct_oauth'] = True
                        context['additional_accounts'] = self.additional_account_access(context)
                        if self.knowledge:
                            context['capabilities'].append('read_agent_knowledge')
                    try:
                        prefer_clickup = (any(context.get(key) for key in ('clickup_task_requested',
                            'clickup_task_needs_title', 'clickup_reminder_requested', 'clickup_task_update_requested')) or
                            re.search(r'\bclickup\b', message, re.IGNORECASE))
                        preferred = context.get('google_write_toolkit') or ('clickup' if prefer_clickup else provider_hint(message))
                        options = {'preferred_toolkit': preferred} if preferred else {}
                        integration = self.shared_tool_request('whatsapp_agent_read_tools', context, **options)
                    except BrokerError:
                        integration = {}
                    connected = integration.get('tools', [])
                    writes = integration.get('write_tools', [])
                    account_tools = integration.get('account_tools')
                    if isinstance(account_tools, list) and account_tools:
                        context['account_tools'] = account_tools
                    if isinstance(writes, list):
                        context['capabilities'].extend(name for name in writes
                            if isinstance(name, str) and name in GOOGLE_WRITE_ACTIONS
                            and GOOGLE_WRITE_ACTIONS[name].toolkit == context.get('google_write_toolkit'))
                    if isinstance(connected, list):
                        context['capabilities'].extend(name for name in connected
                            if isinstance(name, str) and name in CONNECTED_READ_ACTIONS)
                        if 'clickup_list_workspaces' in connected:
                            context['clickup_connected'] = True
                            if context.get('clickup_task_requested'):
                                context['capabilities'].append('clickup_prepare_task')
                            if context.get('clickup_task_update_requested'):
                                context['capabilities'].append(CLICKUP_UPDATE_TOOL)
                elif self.shared_integrations is None:
                    calendar_actor = self.calendar_actor(context)
                    if calendar_actor and self.calendar.available(calendar_actor):
                        context['capabilities'].append(CALENDAR_TOOL)
                if context.get('clickup_connected'):
                    if len(context.get('clickup_update_targets', ())) > 1:
                        answer = 'Qual dessas tarefas você quer editar primeiro? Envie o link e a alteração.'
                    elif context.get('clickup_default_title'):
                        answer = self.create_clickup_in_default_list(context)
                    elif context.get('clickup_task_needs_title'):
                        answer = ('O ClickUp está conectado. Qual é o título da nova tarefa? '
                                  'Pode dizer “Crie a tarefa” seguido do título.')
                    elif context.get('clickup_reminder_requested'):
                        answer = ('Consigo criar uma tarefa no ClickUp por aqui. Para um aviso pessoal com horário, '
                                  'use Lembretes no ClickUp. Se preferir registrar como tarefa, peça para eu criá-la.')
                elif any(context.get(key) for key in ('clickup_task_requested', 'clickup_task_needs_title',
                                                       'clickup_reminder_requested', 'clickup_task_update_requested')):
                    answer = 'O acesso ao ClickUp está indisponível agora. Confira a conexão em Integrações no Doers.'
            if (answer is None and group and context['gustavo_defaults']
                    and context['role'] in ('admin', 'operator', 'member')
                    and group_reminder_requested(item.get('addressed_request', message))):
                context['capabilities'] = [REMINDER_TOOL]
                context['reminder_request'] = ' '.join(item.get('addressed_request', message).casefold().split())
                context['privacy']['origin_only'] = True
            if answer is None:
                if (context['gustavo_defaults'] and not admin_mode and not item.get('attachment')
                        and context['role'] in ('member', 'operator', 'admin')
                        and REMINDER_TOOL not in context['capabilities']):
                    context['capabilities'].append(FILE_TOOL)
                actions = {name: (lambda arguments, ctx, tool=name: self.action(tool, arguments, ctx))
                           for name in ACTION_SCHEMAS if (name in ADMIN_ACTIONS) == admin_mode}
                responder = self.responder_factory(actions=actions, authorize=self.authorize)
                history = ([] if admin_mode or self.store.dm_only(context) or self.store.origin_only(context)
                           else self.store.history(context))
                if group and REMINDER_TOOL not in context['capabilities'] and context['chat_id'] == self.context_group:
                    context['group_context'] = self.group_context(context)
                    context['group_archive'] = self.group_archive
                    history = [row for row in history if group_context_entry(row.get('content', ''))]
                elif group and REMINDER_TOOL not in context['capabilities'] and (group['observe'] or group['trigger'] == 'observe'):
                    with self.store.authorized(context):
                        observed = self.store.db.execute('SELECT content FROM wa_observed WHERE scope=? AND chat=? AND epoch=? ORDER BY rowid DESC LIMIT 8',
                            (self.store.key, context['chat_id'], context['epoch'])).fetchall()
                        history = [dict(role='user', content='Mensagem anterior neste grupo: ' + row[0]) for row in reversed(observed)] + history
                answer = responder.reply(message, history, context)
                proposal = context['turn_state'].get('clickup_task')
                if proposal:
                    if context.get('clickup_confirm_destination'):
                        schedule = self.clickup_task_schedule(proposal)
                        details = f'{schedule} ' if schedule else ''
                        answer = (
                            f'Posso criar “{proposal["name"]}” na sua lista padrão “{proposal["list_name"]}”. '
                            f'{details}Para confirmar esse destino, responda “confirmar tarefa {proposal["code"]}”.'
                        )
                    else:
                        answer = self.confirm_clickup_task(context, proposal['code'], list_name=proposal.get('list_name'))
                if receipt := context['turn_state'].get('gmail_receipt'):
                    answer = f'E-mail enviado para {", ".join(receipt["to"])}. Assunto “{receipt["subject"]}”.'
                elif context['turn_state'].get('gmail_send_uncertain'):
                    answer = 'O Gmail ainda não confirmou o envio. Confira a pasta Enviados antes de pedir outro envio.'
            self.deliver(context, context['chat_id'], answer, resources=context['resources_used'])
            if (not admin_mode and not self.store.dm_only(context) and not self.store.origin_only(context) and
                  (not voice_note or message)):
                self.store.remember(context, message, answer)
            outcome = 'delivered'
        except DelegationApplied as applied:
            # No more model work after an access change. A fresh, public-only
            # context may send this fixed acknowledgement under the new epoch.
            try:
                self.deliver(applied.context, applied.context['chat_id'], applied.ack)
                outcome = 'access_updated'
            except PublicAccessDenied:
                outcome = 'revoked'
            except Exception:
                outcome = 'access_updated_delivery_unconfirmed'
        except PublicAccessDenied:
            outcome = 'revoked'
        except BrokerError:
            outcome = 'failed'
        except Exception:
            # No provider payload, credentials or user content in error logs.
            pass
        finally:
            if claimed:
                with self.store.lock:
                    self.store.db.execute('BEGIN IMMEDIATE')
                    try:
                        if item.get('additional_disconnect_intent'):
                            self.store.db.execute('DELETE FROM wa_additional_disconnect WHERE scope=? AND person=? AND chat=? '
                                'AND event_key=? AND (alias IS NULL OR ?)',
                                (*self.additional_disconnect_scope(context), item['event_key'], outcome != 'delivered'))
                        self.store.db.execute('UPDATE wa_events SET state=? WHERE scope=? AND key=?',
                            (outcome, self.store.key, item['event_key']))
                        self.store.db.execute("UPDATE wa_inbox SET state=?,payload='{}' WHERE scope=? AND key=?",
                            (outcome, self.store.key, item['event_key']))
                        self.store.db.execute('COMMIT')
                    except Exception:
                        self.store.db.execute('ROLLBACK'); raise

    def start(self):
        with self.store.lock:
            if self.worker is not None: return
            self.events = queue.Queue(maxsize=32)
            # Never replay a run that may already have changed a task or sent text.
            self.store.db.execute("UPDATE wa_events SET state='interrupted' WHERE scope=? AND key IN "
                "(SELECT key FROM wa_inbox WHERE scope=? AND state='running')", (self.store.key, self.store.key))
            self.store.db.execute("UPDATE wa_inbox SET state='interrupted',payload='{}' WHERE scope=? AND state='running'", (self.store.key,))
            rows = self.store.db.execute("SELECT payload FROM wa_inbox WHERE scope=? AND state='queued' ORDER BY created LIMIT 32", (self.store.key,)).fetchall()
            for row in rows: self.events.put_nowait(json.loads(row[0]))
        def work():
            while True:
                item = self.events.get()
                try: self.process(item)
                finally: self.events.task_done()
        self.worker = threading.Thread(target=work, name='doers-whatsapp-public', daemon=True)
        self.worker.start()
        if self.managed and self.store.scope[0] == GUSTAVO_ORG:
            def schedule():
                while True:
                    self.send_due_routines()
                    time.sleep(10)
            threading.Thread(target=schedule, name='doers-whatsapp-routines', daemon=True).start()
        if self.managed and self.shared_integrations and self.oauth_notice_people:
            def poll_oauth_notices():
                while True:
                    try:
                        self.send_oauth_notices()
                    except sqlite3.OperationalError:
                        # A transient database lock should not stop later notices.
                        pass
                    time.sleep(5)
            threading.Thread(target=poll_oauth_notices, name='doers-whatsapp-oauth-notices', daemon=True).start()


def server(controller, path, peer_uid, admin=False):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(12)
            _, user, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if user != peer_uid: return
            try:
                raw = self.rfile.readline(131073)
                if len(raw) > 131072 or not raw.endswith(b'\n'): raise BrokerError('invalid_change', 400)
                body = json.loads(raw)
                if not isinstance(body, dict): raise BrokerError('invalid_change', 400)
                result = controller.admin(**body) if admin else controller.gateway(**body)
                response = dict(data=result)
            except BrokerError as exc: response = dict(error=dict(code=exc.code, status=exc.status))
            except Exception: response = dict(error=dict(code='policy_unavailable', status=503))
            encoded = json.dumps(response, ensure_ascii=False).encode() + b'\n'
            if len(encoded) > 1048576: encoded = b'{"error":{"code":"policy_unavailable","status":503}}\n'
            self.wfile.write(encoded)
    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True
        request_queue_size = 16
    path = Path(path)
    if path.is_symlink() or not path.parent.is_dir(): raise ValueError('unsafe_access_socket')
    if path.exists():
        if not path.is_socket(): raise ValueError('unsafe_access_socket')
        path.unlink()
    listener = Server(str(path), Handler)
    path.chmod(0o660)
    return listener


def main():
    parser = argparse.ArgumentParser()
    for key in ('binding', 'database', 'admin_socket', 'gateway_socket', 'office_socket'): parser.add_argument('--' + key.replace('_', '-'), required=True)
    parser.add_argument('--integration-socket')
    args = parser.parse_args()
    os.umask(0o077)
    identity = json.loads(Path(args.binding).read_text())
    store = AccessStore(args.database, (identity['organization_id'], identity['agent_id'], 'default'),
                        public_voice_notes=os.environ.get('DOERS_WHATSAPP_PUBLIC_VOICE_NOTES') == '1')
    managed = os.environ.get('DOERS_WHATSAPP_ACCESS_MANAGED') == '1'
    voice_transcriber = None
    if managed and os.environ.get('DOERS_WHATSAPP_VOICE_NOTES') == '1':
        from backend.whatsapp_voice import transcribe as voice_transcriber
    calendar = CalendarClient(store.scope, args.integration_socket) if args.integration_socket else None
    shared_access = (identity.get('whatsapp_shared_agent_access') is True
                     or os.environ.get('DOERS_WHATSAPP_SHARED_AGENT_ACCESS') == '1')
    shared = OperationClient(args.integration_socket) if shared_access and args.integration_socket else None
    if shared is not None:
        shared.operation_timeouts = {CRM_WORKBOOK_OPERATION: 105}
    group_context = None
    archive = []
    dm_readers = []
    group_config = Path(os.environ.get('HERMES_HOME', '/tenant/home')) / 'whatsapp' / 'group-context.json'
    if managed and group_config.is_file():
        config = json.loads(group_config.read_text())
        group_context = config['group_id']
        archive = config.get('archive', [])
        dm_readers = config.get('dm_readers', [])
    if (not isinstance(archive, list) or any(not isinstance(item, str) or not item.strip() for item in archive)
            or sum(map(len, archive)) > 12000):
        raise ValueError('invalid WhatsApp group archive')
    if not isinstance(dm_readers, list):
        raise ValueError('invalid WhatsApp group archive readers')
    controller = AccessController(store, OperationClient(args.office_socket), managed=managed,
                                  voice_transcriber=voice_transcriber, calendar=calendar,
                                  calendar_actors=identity.get('calendar_whatsapp_actors'), shared_integrations=shared,
                                  cron_people=identity.get('whatsapp_native_cron_people', ()),
                                  additional_account_people=identity.get('whatsapp_additional_account_people', ()),
                                  oauth_notice_people=identity.get('whatsapp_oauth_notice_people', ()),
                                  agenda_pilot_people=identity.get('whatsapp_agenda_pilot_people', ()),
                                  connection_pilot_people=identity.get('whatsapp_connection_pilot_people', ()),
                                  agenda_read_pilot_person=identity.get('whatsapp_agenda_read_pilot_person'),
                                  knowledge=(lambda: memory_payload('/tenant/home')) if shared else None,
                                  group_integration_chats=identity.get('whatsapp_group_integration_chats', ()),
                                  context_group=group_context, group_archive=archive, group_dm_readers=dm_readers)
    controller.start()
    admin = server(controller, args.admin_socket, 999, True)
    gateway = server(controller, args.gateway_socket, os.getuid())
    threading.Thread(target=admin.serve_forever, daemon=True).start()
    try: gateway.serve_forever()
    finally: admin.server_close(); gateway.server_close()


if __name__ == '__main__': main()
