"""Durable, authenticated Slack ingress through the Office/Hermes run path.

The Office broker verifies Slack's signed Events API body itself before resolving
the actor from its private binding. Delivery is possible only through an injected
transport. Uncertain writes are never retried.
"""
import asyncio
from concurrent.futures import TimeoutError as FutureTimeout
import hashlib
import hmac
import json
import re
import time
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from backend.office_actions import TERMINAL
from backend.office_view import PROFILE_ID, iso
from backend.operations import BrokerError


MAX_BINDINGS = 64
MAX_PARTICIPANTS = 256
MAX_EVENT_BYTES = 64 * 1024
MAX_INPUT_TEXT = 4000
MAX_OUTPUT_TEXT = 4000
MAX_EVENTS_PER_TARGET = 10000
SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}')
SLACK_TS = re.compile(r'[0-9]{1,16}\.[0-9]{1,9}')
EVENT_TYPES = frozenset(('app_mention', 'message'))
SIGNATURE = re.compile(r'v0=[a-f0-9]{64}')
MAX_SIGNATURE_AGE = 5 * 60


def verify_slack_signature(raw_body, timestamp, signature, secret, *, now=None):
    """Verify Slack's v0 signature over the exact, bounded request body."""
    if (not isinstance(raw_body, str) or not isinstance(timestamp, str) or
            not re.fullmatch(r'[0-9]{1,16}', timestamp) or
            not isinstance(signature, str) or not SIGNATURE.fullmatch(signature) or
            not isinstance(secret, str)):
        raise BrokerError('invalid_slack_signature', 401)
    body = raw_body.encode('utf-8')
    if len(body) > MAX_EVENT_BYTES:
        raise BrokerError('slack_event_too_large', 413)
    sent_at = int(timestamp)
    current = time.time() if now is None else now
    if abs(current - sent_at) > MAX_SIGNATURE_AGE:
        raise BrokerError('stale_slack_signature', 401)
    expected = 'v0=' + hmac.new(secret.encode(), b'v0:' + timestamp.encode() + b':' + body,
                                hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise BrokerError('invalid_slack_signature', 401)
    return body


class HermesSlackTransport:
    """Adapt Hermes' supported ``BasePlatformAdapter.send`` interface.

    The live adapter keeps Slack credentials and workspace selection. Office only
    supplies the authorized channel, root thread and authenticated workspace id.
    """

    def __init__(self, adapter, event_loop, timeout=12):
        sender = getattr(adapter, 'send', None)
        if (not callable(sender) or not isinstance(event_loop, asyncio.AbstractEventLoop) or
                not event_loop.is_running() or type(timeout) not in (int, float) or
                not 0 < timeout <= 30):
            raise ValueError('Invalid Hermes Slack adapter')
        self.sender, self.event_loop, self.timeout = sender, event_loop, timeout

    async def _send(self, team_id, channel_id, thread_ts, text):
        return await self.sender(
            channel_id, text, reply_to=thread_ts,
            metadata={'team_id': team_id, 'thread_id': thread_ts})

    def post_message(self, *, team_id, channel_id, thread_ts, text, idempotency_key):
        # The native interface has no idempotency parameter. Office therefore
        # records ``sending`` before this call and never retries an unknown result.
        del idempotency_key
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if current_loop is self.event_loop:
            raise RuntimeError('Hermes Slack transport cannot block the gateway event loop')
        future = asyncio.run_coroutine_threadsafe(
            self._send(team_id, channel_id, thread_ts, text), self.event_loop)
        try:
            result = future.result(self.timeout)
        except FutureTimeout:
            future.cancel()
            raise TimeoutError('Hermes Slack adapter timed out') from None
        success = result.get('success') if isinstance(result, dict) else getattr(result, 'success', None)
        message_id = result.get('message_id') if isinstance(result, dict) else getattr(result, 'message_id', None)
        if success is not True or not isinstance(message_id, str):
            raise RuntimeError('Hermes Slack adapter did not confirm delivery')
        return {'ts': message_id}


def _slack_id(value):
    if not isinstance(value, str) or not SLACK_ID.fullmatch(value):
        raise BrokerError('invalid_slack_event', 400)
    return value


def _slack_ts(value):
    if not isinstance(value, str) or not SLACK_TS.fullmatch(value):
        raise BrokerError('invalid_slack_event', 400)
    return value


def _canonical_uuid(value):
    try:
        result = str(UUID(value))
        if result != value:
            raise ValueError()
        return result
    except (ValueError, TypeError, AttributeError):
        raise ValueError('Invalid Slack channel binding UUID') from None


class SlackTeamChannels:
    """Authorize one exact destination and persist its native run and delivery."""

    def __init__(self, office, bindings=(), transport=None, capabilities=None,
                 signing_secrets=None):
        self.office, self.db = office, office.db
        self.transport, self.capabilities = transport, capabilities
        if not isinstance(bindings, list) or len(bindings) > MAX_BINDINGS:
            raise ValueError('Invalid Slack team channel bindings')
        self.bindings, self.destinations = {}, {}
        destinations = set()
        for item in bindings:
            if not isinstance(item, dict) or set(item) != {
                    'organization_id', 'agent_id', 'actor_id', 'profile_id',
                    'app_id', 'team_id', 'channel_id', 'participant_user_ids', 'event_types'}:
                raise ValueError('Invalid Slack team channel binding')
            organization = _canonical_uuid(item['organization_id'])
            agent = _canonical_uuid(item['agent_id'])
            actor = _canonical_uuid(item['actor_id'])
            profile = item['profile_id']
            try:
                app = _slack_id(item['app_id'])
                team, channel = _slack_id(item['team_id']), _slack_id(item['channel_id'])
                participant_values = item['participant_user_ids']
                participants = frozenset(_slack_id(value) for value in participant_values)
            except (BrokerError, TypeError):
                raise ValueError('Invalid Slack team channel binding') from None
            event_types = item['event_types']
            if ((organization, agent) not in office.bindings or
                    not isinstance(profile, str) or not PROFILE_ID.fullmatch(profile) or
                    profile not in office.bindings[(organization, agent)] or
                    not isinstance(participant_values, list) or
                    not 1 <= len(participants) == len(participant_values) <= MAX_PARTICIPANTS or
                    not isinstance(event_types, list) or not event_types or
                    len(event_types) != len(set(event_types)) or not set(event_types) <= EVENT_TYPES):
                raise ValueError('Invalid Slack team channel binding')
            if (team, channel) in destinations:
                raise ValueError('Slack destination is bound more than once')
            destinations.add((team, channel))
            binding = {
                'profile': profile, 'app': app, 'participants': participants,
                'event_types': frozenset(event_types),
            }
            self.bindings[(organization, agent, actor, team, channel)] = binding
            self.destinations[(organization, agent, team, channel)] = (actor, binding)
        if self.bindings and (transport is None or capabilities is None or
                              not callable(getattr(capabilities, 'authorize_slack_team_channel', None))):
            raise ValueError('Slack transport and capability adapter are required')
        required_teams = {key[3] for key in self.bindings}
        if signing_secrets is None:
            signing_secrets = {}
        if (not isinstance(signing_secrets, dict) or set(signing_secrets) != required_teams or
                any(not isinstance(secret, str) or not 16 <= len(secret) <= 256 or
                    any(ord(character) < 33 or ord(character) > 126 for character in secret)
                    for secret in signing_secrets.values())):
            raise ValueError('Invalid Slack signing secrets')
        self.signing_secrets = dict(signing_secrets)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_slack_events (
              team_id TEXT NOT NULL, event_id TEXT NOT NULL, digest TEXT NOT NULL,
              organization TEXT NOT NULL, agent TEXT NOT NULL, actor TEXT NOT NULL,
              profile TEXT NOT NULL, channel_id TEXT NOT NULL, slack_user_id TEXT NOT NULL,
              event_type TEXT NOT NULL, message_ts TEXT NOT NULL, thread_ts TEXT NOT NULL,
              input_text TEXT NOT NULL, conversation_id TEXT NOT NULL, run_id TEXT NOT NULL,
              status TEXT NOT NULL, response_text TEXT NOT NULL, delivery_key TEXT NOT NULL,
              account_ref TEXT, outbound_ts TEXT, last_error TEXT,
              created REAL NOT NULL, updated REAL NOT NULL,
              PRIMARY KEY(team_id,event_id));
            CREATE INDEX IF NOT EXISTS office_slack_thread
              ON office_slack_events(organization,agent,team_id,channel_id,thread_ts,created,event_id);
            CREATE INDEX IF NOT EXISTS office_slack_delivery
              ON office_slack_events(status,updated);
        ''')
        columns = {row['name'] for row in self.db.execute('PRAGMA table_info(office_slack_events)')}
        if 'account_ref' not in columns:
            self.db.execute('ALTER TABLE office_slack_events ADD COLUMN account_ref TEXT')
        # A stopped process cannot know if a transport call in progress was accepted.
        self.db.execute("""UPDATE office_slack_events SET status='uncertain',
            last_error='delivery_outcome_unknown',updated=? WHERE status='sending'""", (time.time(),))

    @staticmethod
    def _public(row):
        return {
            'event_id': row['event_id'], 'status': row['status'],
            'identity': {'organization_id': row['organization'], 'agent_id': row['agent'],
                         'actor_id': row['actor'], 'profile_id': row['profile']},
            'destination': {'team_id': row['team_id'], 'channel_id': row['channel_id'],
                            'thread_ts': row['thread_ts']},
            'conversation_id': row['conversation_id'], 'outbound_ts': row['outbound_ts'],
            'created_at': iso(row['created']), 'updated_at': iso(row['updated']),
        }

    @staticmethod
    def _normalize(payload):
        try:
            raw = json.dumps(payload, ensure_ascii=True, allow_nan=False,
                             separators=(',', ':')).encode()
        except (ValueError, TypeError, RecursionError):
            raise BrokerError('invalid_slack_event', 400) from None
        if len(raw) > MAX_EVENT_BYTES:
            raise BrokerError('slack_event_too_large', 413)
        if not isinstance(payload, dict) or not isinstance(payload.get('event'), dict):
            raise BrokerError('invalid_slack_event', 400)
        event = payload['event']
        event_type = event.get('type')
        if event_type not in EVENT_TYPES or event.get('subtype') is not None or event.get('bot_id') is not None:
            raise BrokerError('unsupported_slack_event', 400)
        content = event.get('text')
        if (not isinstance(content, str) or not content.strip() or len(content) > MAX_INPUT_TEXT or
                any(ord(character) < 32 and character not in '\n\r\t' for character in content)):
            raise BrokerError('invalid_slack_event', 400)
        message_ts = _slack_ts(event.get('ts'))
        return {
            'event_id': _slack_id(payload.get('event_id')),
            'team': _slack_id(payload.get('team_id')),
            'channel': _slack_id(event.get('channel')),
            'user': _slack_id(event.get('user')), 'event_type': event_type,
            'message_ts': message_ts,
            'thread_ts': _slack_ts(event.get('thread_ts', message_ts)),
            'text': content.strip(),
        }

    @staticmethod
    def _digest(event):
        return hashlib.sha256(json.dumps(event, sort_keys=True, ensure_ascii=True,
                                         separators=(',', ':')).encode()).hexdigest()

    def _signed_event(self, scope, raw_body, timestamp, signature):
        try:
            payload = json.loads(raw_body)
            team = _slack_id(payload.get('team_id')) if isinstance(payload, dict) else None
        except (json.JSONDecodeError, BrokerError):
            raise BrokerError('invalid_slack_event', 400) from None
        secret = self.signing_secrets.get(team)
        if secret is None:
            raise BrokerError('invalid_slack_signature', 401)
        verify_slack_signature(raw_body, timestamp, signature, secret)
        event = self._normalize(payload)
        target = self.destinations.get((*scope, event['team'], event['channel']))
        if target is None:
            raise BrokerError('slack_destination_forbidden', 403)
        actor, binding = target
        if payload.get('type') != 'event_callback' or payload.get('api_app_id') != binding['app']:
            raise BrokerError('slack_app_forbidden', 403)
        context = (*scope, actor)
        # Reuse the complete authorization gate after authentication resolved
        # the actor; destination alone never grants a participant or event type.
        binding = self._binding(context, event)
        return context, event, binding

    def _binding(self, context, event):
        binding = self.bindings.get((*context, event['team'], event['channel']))
        if binding is None:
            raise BrokerError('slack_destination_forbidden', 403)
        if event['user'] not in binding['participants']:
            raise BrokerError('slack_participant_forbidden', 403)
        if event['event_type'] not in binding['event_types']:
            raise BrokerError('unsupported_slack_event', 400)
        return binding

    def _capable(self, context, binding, event):
        try:
            allowed = self.capabilities.authorize_slack_team_channel(
                organization_id=context[0], agent_id=context[1], actor_id=context[2],
                profile_id=binding['profile'], team_id=event['team'],
                channel_id=event['channel'], slack_user_id=event['user'],
                operation='receive_and_reply')
        except Exception:
            allowed = False
        if allowed is not True:
            raise BrokerError('slack_capability_unavailable', 403)

    def _row(self, team, event_id):
        return self.db.execute('SELECT * FROM office_slack_events WHERE team_id=? AND event_id=?',
                               (team, event_id)).fetchone()

    def ingest_signed(self, scope, raw_body, timestamp, signature):
        context, event, binding = self._signed_event(scope, raw_body, timestamp, signature)
        self._capable(context, binding, event)
        digest = self._digest(event)
        with self.office.action_lock, self.office.lock:
            request_key = str(uuid5(NAMESPACE_URL,
                                    'doers:slack:event:' + event['team'] + ':' + event['event_id']))
            delivery_key = str(uuid5(NAMESPACE_URL,
                                     'doers:slack:delivery:' + event['team'] + ':' + event['event_id']))
            self.db.execute('BEGIN IMMEDIATE')
            try:
                existing = self._row(event['team'], event['event_id'])
                if existing:
                    identity = tuple(existing[key] for key in ('organization', 'agent', 'actor'))
                    if existing['digest'] != digest or identity != context:
                        raise BrokerError('slack_event_conflict', 409)
                    self.db.execute('COMMIT')
                    return {'slack_event': self._public(existing), 'replayed': True}
                total = self.db.execute('''SELECT count(*) FROM office_slack_events
                    WHERE organization=? AND agent=? AND team_id=? AND channel_id=?''',
                    (*context[:2], event['team'], event['channel'])).fetchone()[0]
                if total >= MAX_EVENTS_PER_TARGET:
                    raise BrokerError('slack_event_limit', 429)
                previous = self.db.execute('''SELECT conversation_id FROM office_slack_events
                    WHERE organization=? AND agent=? AND team_id=? AND channel_id=? AND thread_ts=?
                    ORDER BY created,event_id LIMIT 1''',
                    (*context[:2], event['team'], event['channel'], event['thread_ts'])).fetchone()
                now = time.time()
                if previous:
                    conversation = self.office._owned(context, previous['conversation_id'])
                    if conversation['status'] not in TERMINAL:
                        raise BrokerError('office_busy', 409)
                    message_total = self.db.execute('SELECT count(*) FROM office_messages WHERE conversation=?',
                                                    (conversation['id'],)).fetchone()[0]
                    if message_total >= 200:
                        raise BrokerError('office_limit', 429)
                    conversation_id = conversation['id']
                    request_body = {'message': event['text'], 'idempotency_key': request_key,
                                    'conversation_id': conversation_id}
                else:
                    conversation_total = self.db.execute('''SELECT count(*) FROM office_conversations
                        WHERE organization=? AND agent=? AND actor=?''', context).fetchone()[0]
                    if conversation_total >= 100:
                        raise BrokerError('office_limit', 429)
                    conversation_id = str(uuid4())
                    self.db.execute('''INSERT INTO office_conversations(
                        id,organization,agent,actor,kind,title,profiles,status,created,updated,purpose)
                        VALUES(?,?,?,?,?,?,?,?,?,?,NULL)''',
                        (conversation_id, *context, 'chat', 'Slack · ' + event['channel'],
                         json.dumps([binding['profile']]), 'queued', now, now))
                    request_body = {'kind': 'chat', 'profile_ids': [binding['profile']],
                                    'message': event['text'], 'title': 'Slack · ' + event['channel'],
                                    'idempotency_key': request_key}
                request_scope = ':'.join((*context, request_key))
                request_digest = hashlib.sha256(json.dumps(
                    request_body, sort_keys=True).encode()).hexdigest()
                if self.db.execute('SELECT 1 FROM office_requests WHERE scope=?',
                                   (request_scope,)).fetchone():
                    raise BrokerError('idempotency_conflict', 409)
                self.db.execute('INSERT INTO office_requests VALUES(?,?,?)',
                                (request_scope, request_digest, conversation_id))
                run_ids = self.office._enqueue(context, conversation_id, [binding['profile']],
                                               event['text'], 'chat', now)
                if len(run_ids) != 1:
                    raise BrokerError('office_result_missing', 409)
                self.db.execute('''INSERT INTO office_slack_events(
                    team_id,event_id,digest,organization,agent,actor,profile,
                    channel_id,slack_user_id,event_type,message_ts,thread_ts,input_text,
                    conversation_id,run_id,status,response_text,delivery_key,account_ref,
                    outbound_ts,last_error,created,updated) VALUES(
                    ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                    event['team'], event['event_id'], digest, *context, binding['profile'],
                    event['channel'], event['user'], event['event_type'], event['message_ts'],
                    event['thread_ts'], event['text'], conversation_id, run_ids[0], 'accepted', '',
                    delivery_key, None, None, None, now, now))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            return {'slack_event': self._public(self._row(event['team'], event['event_id'])),
                    'replayed': False}

    def get(self, context, team_id, event_id):
        row = self._row(_slack_id(team_id), _slack_id(event_id))
        if row is None or tuple(row[key] for key in ('organization', 'agent', 'actor')) != context:
            raise BrokerError('not_found', 404)
        return {'slack_event': self._public(row)}

    def _still_authorized(self, row):
        binding = self.bindings.get((row['organization'], row['agent'], row['actor'],
                                     row['team_id'], row['channel_id']))
        return bool(binding and binding['profile'] == row['profile'] and
                    row['slack_user_id'] in binding['participants'] and
                    row['event_type'] in binding['event_types'] and
                    row['profile'] in self.office.bindings.get((row['organization'], row['agent']), ()))

    def _row_capable(self, row):
        binding = {'profile': row['profile']}
        event = {'team': row['team_id'], 'channel': row['channel_id'],
                 'user': row['slack_user_id']}
        try:
            self._capable((row['organization'], row['agent'], row['actor']), binding, event)
            return True
        except BrokerError:
            return False

    def authorize_run(self, run):
        """Gate one not-yet-admitted native run while Office holds action_lock."""
        with self.office.lock:
            row = self.db.execute('''SELECT * FROM office_slack_events
                WHERE run_id=? AND status='accepted' ''', (run['id'],)).fetchone()
        if row is None:
            return True
        allowed = self._still_authorized(row) and self._row_capable(row)
        if allowed:
            return True
        with self.office.lock:
            now = time.time()
            self.db.execute("""UPDATE office_slack_events SET status='revoked',
                last_error='slack_authorization_revoked',updated=?
                WHERE team_id=? AND event_id=? AND status='accepted'""",
                (now, row['team_id'], row['event_id']))
            self.db.execute("""UPDATE office_runs SET status='cancelled',
                error='slack_authorization_revoked',updated=?
                WHERE id=? AND native_run IS NULL AND status='queued'""", (now, row['run_id']))
        return False

    def _prepare(self, row, account_ref=None):
        run = self.db.execute('''SELECT * FROM office_runs
            WHERE id=? AND conversation=? AND profile=?''',
            (row['run_id'], row['conversation_id'], row['profile'])).fetchone()
        if run is None:
            self.db.execute("""UPDATE office_slack_events SET status='failed',
                last_error='office_result_missing',updated=? WHERE team_id=? AND event_id=?""",
                (time.time(), row['team_id'], row['event_id']))
            return None
        if run['status'] not in TERMINAL:
            return None
        if run['status'] != 'completed':
            self.db.execute("""UPDATE office_slack_events SET status='failed',last_error=?,updated=?
                WHERE team_id=? AND event_id=?""",
                ('office_run_' + run['status'], time.time(), row['team_id'], row['event_id']))
            return None
        response = self.office.media.public_text(run['output']).strip()
        if not response:
            self.db.execute("""UPDATE office_slack_events SET status='failed',
                last_error='office_output_missing',updated=? WHERE team_id=? AND event_id=?""",
                (time.time(), row['team_id'], row['event_id']))
            return None
        if len(response) > MAX_OUTPUT_TEXT:
            response = response[:MAX_OUTPUT_TEXT - 1].rstrip() + '…'
        self.db.execute("""UPDATE office_slack_events SET status='sending',response_text=?,account_ref=?,
            last_error=NULL,updated=? WHERE team_id=? AND event_id=? AND status='accepted'""",
            (response, account_ref, time.time(), row['team_id'], row['event_id']))
        return self._row(row['team_id'], row['event_id'])

    def deliver_ready(self, limit=12):
        """Deliver completed native runs once; uncertain outcomes remain blocked."""
        if type(limit) is not int or not 1 <= limit <= 12:
            raise ValueError('Invalid Slack delivery batch')
        delivered = []
        with self.office.lock:
            rows = self.db.execute("""SELECT team_id,event_id FROM office_slack_events
                WHERE status='accepted' ORDER BY created,event_id LIMIT ?""", (limit,)).fetchall()
        for stored in rows:
            # action_lock prevents two tick workers from calling transport for one row.
            with self.office.action_lock:
                with self.office.lock:
                    row = self._row(stored['team_id'], stored['event_id'])
                    if row is None or row['status'] != 'accepted':
                        continue
                    if not self._still_authorized(row):
                        self.db.execute("""UPDATE office_slack_events SET status='revoked',
                            last_error='slack_authorization_revoked',updated=?
                            WHERE team_id=? AND event_id=? AND status='accepted'""",
                            (time.time(), row['team_id'], row['event_id']))
                        continue
                if not self._row_capable(row):
                    with self.office.lock:
                        self.db.execute("""UPDATE office_slack_events SET status='revoked',
                            last_error='slack_authorization_revoked',updated=?
                            WHERE team_id=? AND event_id=? AND status='accepted'""",
                            (time.time(), row['team_id'], row['event_id']))
                    continue
                with self.office.lock:
                    row = self._row(stored['team_id'], stored['event_id'])
                    if row is None or row['status'] != 'accepted' or not self._still_authorized(row):
                        continue
                    account_ref = None
                    proof = getattr(self.transport, 'proof_account_ref', None)
                    if callable(proof):
                        try:
                            account_ref = proof(
                                organization_id=row['organization'], agent_id=row['agent'],
                                actor_id=row['actor'], profile_id=row['profile'],
                                team_id=row['team_id'])
                        except Exception:
                            self.db.execute("""UPDATE office_slack_events SET status='revoked',
                                last_error='slack_authorization_revoked',updated=?
                                WHERE team_id=? AND event_id=? AND status='accepted'""",
                                (time.time(), row['team_id'], row['event_id']))
                            continue
                    row = self._prepare(row, account_ref)
                    if row is None or row['status'] != 'sending':
                        continue
                    request = {'team_id': row['team_id'], 'channel_id': row['channel_id'],
                               'thread_ts': row['thread_ts'], 'text': row['response_text'],
                               'idempotency_key': row['delivery_key']}
                try:
                    result = self.transport.post_message(**request)
                    outbound_ts = _slack_ts(result.get('ts') if isinstance(result, dict) else None)
                except Exception:
                    with self.office.lock:
                        self.db.execute("""UPDATE office_slack_events SET status='uncertain',
                            last_error='delivery_outcome_unknown',updated=?
                            WHERE team_id=? AND event_id=? AND status='sending'""",
                            (time.time(), row['team_id'], row['event_id']))
                    continue
                with self.office.lock:
                    self.db.execute("""UPDATE office_slack_events SET status='delivered',outbound_ts=?,
                        last_error=NULL,updated=? WHERE team_id=? AND event_id=? AND status='sending'""",
                        (outbound_ts, time.time(), row['team_id'], row['event_id']))
                    delivered.append(self._public(self._row(row['team_id'], row['event_id'])))
        return delivered

    def request_signed(self, operation, scope, **kwargs):
        if operation == 'slack_event_ingest' and set(kwargs) == {'raw_body', 'timestamp', 'signature'}:
            return self.ingest_signed(scope, kwargs['raw_body'], kwargs['timestamp'], kwargs['signature'])
        raise BrokerError('invalid_change', 400)

    def request(self, operation, context, **kwargs):
        if operation == 'slack_event_get' and set(kwargs) == {'team_id', 'event_id'}:
            return self.get(context, kwargs['team_id'], kwargs['event_id'])
        raise BrokerError('invalid_change', 400)
