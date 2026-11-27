"""Confirmed ClickUp writes; the host must supply effective authorization.

Not registered as a Hermes tool until the capabilities and confirmation contract
is integrated. authorize(scope, actor, operation, list_id) must fail closed and
return (account_id, user_id, proxy) for the currently authorized destination.
"""
import json
import secrets
import sqlite3

from backend.clickup_write import (_matches_update, _response, _endpoint, create_task,
                                   get_list, validate_create_task, validate_update_task)
from backend.operations import BrokerError


class ClickUpTaskService:
    def __init__(self, database, authorize):
        self.db = sqlite3.connect(database, isolation_level=None, timeout=5)
        self.db.execute('''CREATE TABLE IF NOT EXISTS clickup_commands (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL,
            payload TEXT NOT NULL, account TEXT NOT NULL, token TEXT NOT NULL,
            state TEXT NOT NULL, result TEXT, PRIMARY KEY(scope, actor, key))''')
        self.authorize = authorize

    def prepare(self, scope, actor, key, operation, list_id, arguments):
        if not all(isinstance(x, str) and 0 < len(x) <= 200 for x in (scope, actor, key)):
            raise BrokerError('invalid_change', 400)
        if not isinstance(arguments, dict):
            raise BrokerError('invalid_change', 400)
        if operation == 'create':
            values = validate_create_task({**arguments, 'list_id': list_id})
        elif operation == 'update':
            values = validate_update_task(arguments)
            validate_create_task({'list_id': list_id, 'name': 'validation'})
        else:
            raise BrokerError('invalid_change', 400)
        payload = json.dumps({'operation': operation, 'list_id': list_id, 'arguments': values},
                             sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        account, user, proxy = self.authorize(scope, actor, operation, list_id)
        target = get_list(proxy, account, user, list_id)
        if operation == 'update':
            task = _response(proxy, account, user, _endpoint(values['task_id']), 'GET')
            if (task.get('id') != values['task_id'] or str((task.get('list') or {}).get('id')) != list_id
                    or task.get('archived') is True):
                raise BrokerError('clickup_destination_mismatch', 409)
            target['task_id'] = values['task_id']
            target['task_name'] = task.get('name')
        token = secrets.token_urlsafe(24)
        self.db.execute('INSERT OR IGNORE INTO clickup_commands VALUES(?,?,?,?,?,?,?,NULL)',
                        (scope, actor, key, payload, account, token, 'prepared'))
        row = self.db.execute('SELECT payload,account,token,state FROM clickup_commands WHERE scope=? AND actor=? AND key=?',
                              (scope, actor, key)).fetchone()
        if row[0] != payload or row[1] != account:
            raise BrokerError('idempotency_conflict', 409)
        return {'confirmation': row[2], 'destination': target, 'operation': operation, 'state': row[3]}

    def confirm(self, scope, actor, key, token):
        row = self.db.execute('SELECT payload,account,token,state,result FROM clickup_commands WHERE scope=? AND actor=? AND key=?',
                              (scope, actor, key)).fetchone()
        if not row or not isinstance(token, str) or not secrets.compare_digest(row[2], token):
            raise BrokerError('clickup_proposal_unavailable', 409)
        payload = json.loads(row[0])
        account, user, proxy = self.authorize(scope, actor, payload['operation'], payload['list_id'])
        if account != row[1]:
            raise BrokerError('clickup_proposal_unavailable', 409)
        if row[3] == 'done':
            return json.loads(row[4])
        if row[3] != 'prepared':
            raise BrokerError('clickup_write_unconfirmed', 409)
        # Recheck destination just before claiming the one allowed write.
        get_list(proxy, account, user, payload['list_id'])
        args = payload['arguments']
        if payload['operation'] == 'update':
            task = _response(proxy, account, user, _endpoint(args['task_id']), 'GET')
            if (task.get('id') != args['task_id'] or str((task.get('list') or {}).get('id')) != payload['list_id']
                    or task.get('archived') is True):
                raise BrokerError('clickup_destination_mismatch', 409)
        claimed = self.db.execute("UPDATE clickup_commands SET state='submitted' WHERE scope=? AND actor=? AND key=? AND state='prepared'",
                                  (scope, actor, key)).rowcount
        if not claimed:
            raise BrokerError('clickup_write_unconfirmed', 409)
        try:
            if payload['operation'] == 'create':
                result = create_task(proxy, account, user, args)
                changes = {'name': args['name']}
            else:
                from backend.clickup_write import update_task
                result = update_task(proxy, account, user, args)
                changes = {k: v for k, v in args.items() if k != 'task_id'}
            task = _response(proxy, account, user, _endpoint(result['id']), 'GET')
            if (str((task.get('list') or {}).get('id')) != payload['list_id'] or
                    not _matches_update(task, result['id'], changes)):
                raise ValueError('readback mismatch')
            result['list_id'] = payload['list_id']
        except Exception:
            raise BrokerError('clickup_write_unconfirmed', 409) from None
        self.db.execute("UPDATE clickup_commands SET state='done',result=? WHERE scope=? AND actor=? AND key=?",
                        (json.dumps(result, ensure_ascii=False), scope, actor, key))
        return result
