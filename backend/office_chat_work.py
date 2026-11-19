"""Chat work intents: trusted per-turn authority and atomic, replay-safe effects."""
import json
import time
from uuid import UUID, uuid5

from backend.office_work import identifier, text
from backend.office_work_proposals import ACTION_START, ordinary_chat, work_action
from backend.operations import BrokerError


class OfficeChatWork:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_chat_work_authority (
              run TEXT PRIMARY KEY, authority TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS office_chat_work_actions (
              run TEXT PRIMARY KEY, conversation TEXT NOT NULL, action TEXT NOT NULL,
              state TEXT NOT NULL, work_id TEXT, error TEXT, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_chat_work_conversation ON office_chat_work_actions(conversation,created);
        ''')

    def validate_authority(self, context, value):
        if value is None:
            return None
        if (not isinstance(value, dict) or set(value) != {'role', 'members', 'members_complete'} or
                value['role'] not in ('owner', 'operator', 'viewer') or
                type(value['members_complete']) is not bool or
                not isinstance(value['members'], list) or len(value['members']) > 50):
            raise BrokerError('invalid_change', 400)
        members, seen = [], set()
        for member in value['members']:
            if not isinstance(member, dict) or set(member) != {'id', 'name'}:
                raise BrokerError('invalid_change', 400)
            member_id = identifier(member['id'])
            if member_id in seen:
                raise BrokerError('invalid_change', 400)
            seen.add(member_id)
            members.append({'id': member_id, 'name': text(member['name'], 160, required=True)})
        return {'role': value['role'], 'members': members, 'actor_id': context[2], 'members_complete': value['members_complete']}

    def bind_page(self, context, authority, reference):
        if reference is None:
            return authority
        if authority is None or authority['role'] not in ('owner', 'operator'):
            raise BrokerError('operator_required', 403)
        if (not isinstance(reference, dict) or set(reference) != {'work_id', 'expected_revision'} or
                type(reference['expected_revision']) is not int or reference['expected_revision'] < 1):
            raise BrokerError('invalid_change', 400)
        page = self.office.work_blocks.page(context, identifier(reference['work_id']))
        if page['revision'] != reference['expected_revision']:
            raise BrokerError('work_revision_conflict', 409)
        page.update(self.office.work_blocks.linked_context(context, page))
        return authority | {'pages': [page]}

    def save_authority(self, run, value):
        if value is not None:
            self.db.execute('INSERT INTO office_chat_work_authority VALUES(?,?)',
                            (run, json.dumps(value, ensure_ascii=True)))

    def authority(self, run):
        row = self.db.execute('SELECT authority FROM office_chat_work_authority WHERE run=?', (run,)).fetchone()
        return json.loads(row['authority']) if row else None

    def trusted_tasks(self, conversation, context):
        rows = self.db.execute('''SELECT DISTINCT work_id FROM office_chat_work_actions
            WHERE conversation=? AND work_id IS NOT NULL ORDER BY created DESC LIMIT 20''', (conversation,)).fetchall()
        fields = ('id', 'revision', 'title', 'assignee_profile_id', 'assignee_user_id', 'due_at', 'status')
        return [{key: item[key] for key in fields} for item in
                (self.office.work_registry.entry(self.office.work_registry.owned(context, row['work_id']), context)
                 for row in rows)]

    def finish(self, run, conversation, output):
        """Called only inside the run completion transaction, never by snapshot/polling."""
        if not ordinary_chat(conversation) or not ACTION_START.search(output):
            return
        if self.db.execute('SELECT 1 FROM office_chat_work_actions WHERE run=?', (run['id'],)).fetchone():
            return
        prose, values = work_action(output)
        action = values['intent'] if values else 'invalid'
        state, work_id, error = 'failed', None, None
        self.db.execute('SAVEPOINT chat_work_action')
        try:
            if values is None:
                raise BrokerError('invalid_work_action', 400)
            authority = self.authority(run['id'])
            if authority is None or authority['role'] not in ('owner', 'operator'):
                raise BrokerError('operator_required', 403)
            context = (conversation['organization'], conversation['agent'], conversation['actor'])
            if authority['actor_id'] != context[2]:
                raise BrokerError('not_found', 404)
            if action == 'patch_blocks':
                turn = self.db.execute('SELECT instructions FROM office_work_turn_context WHERE run=?', (run['id'],)).fetchone()
                trusted = json.loads(turn['instructions'].rsplit('\n', 1)[1]) if turn else {}
                known = {page['work_id']: page['revision'] for page in trusted.get('trusted_pages', [])}
                work_id = identifier(values['work_id'])
                if known.get(work_id) != values['expected_revision']:
                    raise BrokerError('work_revision_conflict', 409)
                self.office.work_blocks.patch(context, work_id, {'expected_revision': values['expected_revision'],
                    'operations': values['operations'], 'idempotency_key': str(uuid5(UUID(run['id']), 'chat-work-blocks'))}, _in_transaction=True)
                state = 'updated'
            else:
                members = [member['id'] for member in authority['members']]
                body = dict(values['changes']) if action == 'update' else {key: values[key] for key in
                        ('title', 'description', 'expected_delivery', 'assignee_profile_id', 'assignee_user_id', 'due_at')}
                body['idempotency_key'] = str(uuid5(UUID(run['id']), 'chat-work-record'))
                existing = None
                if action == 'update':
                    # The model can only edit tasks supplied by this server for this exact turn.
                    turn = self.db.execute('SELECT instructions FROM office_work_turn_context WHERE run=?', (run['id'],)).fetchone()
                    trusted = json.loads(turn['instructions'].rsplit('\n', 1)[1]) if turn else {}
                    known = {item['id']: item['revision'] for item in trusted.get('trusted_tasks', [])}
                    existing = identifier(values['work_id'])
                    if known.get(existing) != values['expected_revision']:
                        raise BrokerError('work_revision_conflict', 409)
                    body['expected_revision'] = values['expected_revision']
                else:
                    body['conversation_id'] = conversation['id']
                if action == 'run_now' and values['assignee_profile_id'] == run['profile']:
                    if not prose.strip():
                        raise BrokerError('work_execution_output_missing', 409)
                    body.update(status='waiting', result_id=run['id'], outcome=prose[:8000])
                item = self.office.work_registry.mutate(context, body, work_id=existing,
                        assignee_user_ids=members, _in_transaction=True)['item']
                work_id = item['id']
                state = 'updated' if action == 'update' else 'created'
                if action == 'run_now' and values['assignee_profile_id'] == run['profile']:
                    state = 'completed'
                elif action in ('schedule', 'run_now'):
                    execution = {'action': action, 'expected_revision': item['revision'],
                                 'idempotency_key': str(uuid5(UUID(run['id']), 'chat-work-execute')),
                                 'timezone': values['timezone']}
                    if action == 'schedule':
                        execution['execute_at'] = values['execute_at']
                    self.office.work_execution.execute(context, work_id, execution, _in_transaction=True)
                    state = 'scheduled' if action == 'schedule' else 'queued'
            self.db.execute('RELEASE chat_work_action')
        except BrokerError as exc:
            self.db.execute('ROLLBACK TO chat_work_action')
            self.db.execute('RELEASE chat_work_action')
            state, work_id, error = 'failed', None, exc.code
        self.db.execute('INSERT INTO office_chat_work_actions VALUES(?,?,?,?,?,?,?)',
                        (run['id'], conversation['id'], action, state, work_id, error, time.time()))

    def confirmed_delivery(self, item):
        """Project only the task's published output, never another run's transcript."""
        execution = item['execution']
        if execution['state'] == 'completed':
            row = self.db.execute('''SELECT d.* FROM office_work_deliveries d
                JOIN office_work_executions e ON e.run_id=d.run_id AND e.work_id=d.work_id
                WHERE d.work_id=? AND e.id=? AND e.state='completed' ''',
                (item['id'], execution['execution_id'])).fetchone()
        elif execution['state'] == 'unscheduled' and item['result_id']:
            row = self.db.execute('SELECT * FROM office_work_deliveries WHERE work_id=? AND run_id=?',
                                  (item['id'], item['result_id'])).fetchone()
        else:
            return None
        if row is None:
            return None
        count = self.db.execute('''SELECT count(*) FROM office_work_delivery_media dm
            JOIN office_media m ON m.id=dm.media_id AND m.status='attached'
            WHERE dm.delivery_id=?''', (row['id'],)).fetchone()[0]
        return {'id': row['id'], 'profile_id': row['profile'], 'text': row['text'][:8000],
                'text_truncated': bool(row['text_truncated']) or len(row['text']) > 8000,
                'attachment_count': count}

    def snapshot(self, conversation):
        context = (conversation['organization'], conversation['agent'], conversation['actor'])
        rows = self.db.execute('''SELECT a.*, r.profile AS origin_profile FROM office_chat_work_actions a
            LEFT JOIN office_runs r ON r.id=a.run AND r.conversation=a.conversation
            WHERE a.conversation=? ORDER BY a.created DESC,a.run DESC LIMIT 20''', (conversation['id'],)).fetchall()
        result = []
        budget = 256 * 1024
        for row in rows:
            item = self.office.work_registry.entry(self.office.work_registry.owned(context, row['work_id']), context) if row['work_id'] else None
            authority = self.authority(row['run']) or {'members': []}
            origin_profile = row['origin_profile']
            origin_authority = authority
            if item:
                item['assignee_name'] = next((member['name'] for member in authority['members']
                    if member['id'] == item['assignee_user_id']), None)
                if row['action'] in ('update', 'patch_blocks'):
                    origin = self.db.execute('''SELECT r.id,r.profile FROM office_chat_work_actions a
                        JOIN office_runs r ON r.id=a.run AND r.conversation=a.conversation
                        WHERE a.conversation=? AND a.work_id=? AND a.action IN ('create','run_now','schedule')
                        ORDER BY a.created,a.run LIMIT 1''', (conversation['id'], row['work_id'])).fetchone()
                    if origin is not None:
                        origin_profile = origin['profile']
                        origin_authority = self.authority(origin['id']) or authority
            state, error = row['state'], row['error']
            if item and item['execution']['state'] != 'unscheduled':
                state = 'scheduled' if item['execution']['state'] == 'pending' and row['action'] == 'schedule' else item['execution']['state']
                error = item['execution'].get('error') or error
                if state in ('failed', 'interrupted') and not error:
                    error = 'work_execution_failed'
            delivery = self.confirmed_delivery(item) if item else None
            if delivery is not None:
                state = 'completed'
            card = {'result_id': row['run'], 'conversation_id': conversation['id'],
                    'action': row['action'], 'state': state,
                    'error': error, 'work_id': row['work_id'], 'item': item,
                    'delegated_by_profile_id': origin_profile,
                    'requested_by_name': next((member['name'] for member in origin_authority['members']
                                               if member['id'] == context[2]), None),
                    'delivery': delivery}
            size = len(json.dumps(card, ensure_ascii=False).encode())
            if size > budget:
                break
            result.append(card)
            budget -= size
        return result[::-1]
