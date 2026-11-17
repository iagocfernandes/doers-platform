"""Opt-in tool bridge for a trusted agent host. Approval never comes from model arguments."""
import copy
import hashlib
import json
import re
from uuid import uuid4

from backend.integration_configurations import SCOPE_KEYS, uuid
from backend.integration_runtime import TOOL_NAME, SENSITIVE_KEYS, _json, _schema
from backend.operations import BrokerError


class IntegrationAgentTools:
    def __init__(self, client, *, organization_id, agent_id, profile_id, actor_id, approve=None):
        uuid(organization_id); uuid(agent_id); uuid(actor_id)
        if not isinstance(profile_id, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile_id):
            raise ValueError('Explicit profile required')
        if approve is not None and not callable(approve):
            raise ValueError('Trusted approval callback required')
        self.client, self.scope, self.actor = client, (organization_id, agent_id, profile_id), actor_id
        self.approve = approve

    def _request(self, operation, **kwargs):
        value = self.client.request(operation, *self.scope[:2], profile_id=self.scope[2], actor_id=self.actor, **kwargs)
        if (not isinstance(value, dict) or any(value.get(key) != item for key, item in
                zip(('organization_id','agent_id','profile_id'), self.scope))):
            raise BrokerError('integration_response_invalid', 503)
        try:
            _json(value)
        except BrokerError:
            raise BrokerError('integration_response_invalid', 503) from None
        return value

    def _connection(self, row, identifier=None, revision=None):
        try:
            if not isinstance(row, dict):
                raise ValueError('Invalid connection')
            uuid(row['id'])
            if (identifier is not None and row['id'] != identifier or
                    type(row['revision']) is not int or not 1 <= row['revision'] <= 2147483647 or
                    revision is not None and row['revision'] != revision or
                    row.get('state') not in ('configured', 'authorization_pending', 'authorized', 'verified', 'error', 'disconnected') or
                    row.get('verification') not in ('verified', 'not_verified') or
                    (row['state'] == 'verified') != (row['verification'] == 'verified')):
                raise ValueError('Invalid connection proof')
            return dict(id=row['id'], revision=row['revision'], state=row['state'], verification=row['verification'])
        except (ValueError, TypeError, KeyError, AttributeError):
            raise BrokerError('integration_response_invalid', 503) from None

    def _safe(self, value):
        if isinstance(value, dict):
            return {self._safe(key): '[REDACTED]' if SENSITIVE_KEYS.search(key) else self._safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._safe(item) for item in value]
        if isinstance(value, str):
            return re.sub(r'(?i)\bBearer\s+[^\s"<>]+', 'Bearer [REDACTED]', value)
        return value

    def catalog(self):
        snapshot = self._request('integration_runtime_snapshot')
        if snapshot.get('runtime_available') is not True:
            return []
        summaries = snapshot.get('connections')
        if not isinstance(summaries, list) or len(summaries) > 24:
            raise BrokerError('integration_response_invalid', 503)
        tools = []
        identifiers, handles = set(), set()
        for summary in summaries:
            summary = self._connection(summary)
            identifier = summary['id']
            if identifier in identifiers:
                raise BrokerError('integration_response_invalid', 503)
            identifiers.add(identifier)
            if summary.get('state') != 'verified':
                continue
            status = self._request('integration_runtime_status', configuration_id=identifier)
            if status.get('runtime_available') is not True:
                raise BrokerError('integration_response_invalid', 503)
            row = self._connection(status.get('connection'), identifier, summary['revision'])
            remote_tools = status['connection'].get('tools')
            if (row['state'] != 'verified' or not isinstance(remote_tools, list) or not 1 <= len(remote_tools) <= 24):
                raise BrokerError('integration_response_invalid', 503)
            for tool in remote_tools:
                if (not isinstance(tool, dict) or not isinstance(tool.get('name'), str) or not TOOL_NAME.fullmatch(tool['name']) or
                        not isinstance(tool.get('description', ''), str) or len(tool.get('description', '')) > 1000 or
                        any(ord(char) < 32 and char not in '\n\t' or ord(char) == 127 for char in tool.get('description', ''))):
                    raise BrokerError('integration_response_invalid', 503)
                schema = tool.get('input_schema')
                try:
                    _schema(schema)
                except BrokerError:
                    raise BrokerError('integration_response_invalid', 503) from None
                if schema not in ({}, True, False) and schema.get('type') != 'object' or self._safe(schema) != schema:
                    raise BrokerError('integration_response_invalid', 503)
                handle = 'integration_'+identifier.replace('-','')+'_'+hashlib.sha256(tool['name'].encode()).hexdigest()[:12]
                if handle in handles:
                    raise BrokerError('integration_response_invalid', 503)
                handles.add(handle)
                tools.append(dict(name=handle, description=self._safe(tool.get('description','')), input_schema=copy.deepcopy(schema),
                                  configuration_id=identifier, revision=row['revision'], remote_tool_name=tool['name'], requires_approval=True))
        if len(tools) > 128 or len(json.dumps(tools, allow_nan=False).encode()) > 32768:
            raise BrokerError('integration_catalog_limit', 409)
        return tools

    def call(self, handle, arguments, *, idempotency_key=None):
        try:
            if not isinstance(handle, str) or not isinstance(arguments, dict):
                raise ValueError('Invalid call')
            arguments = json.loads(_json(arguments, 4096))
            key = str(uuid4()) if idempotency_key is None else uuid(idempotency_key)
        except (BrokerError, ValueError, TypeError, AttributeError):
            raise BrokerError('integration_invalid_input', 400) from None
        # Fresh catalog prevents stale proof or a handle from another binding/profile.
        tool = next((row for row in self.catalog() if row['name'] == handle), None)
        if tool is None:
            raise BrokerError('integration_unknown_tool', 400)
        _schema(tool['input_schema'], arguments, validate=True)
        context = dict(organization_id=self.scope[0], agent_id=self.scope[1], profile_id=self.scope[2],
                actor_id=self.actor, configuration_id=tool['configuration_id'], tool_name=tool['remote_tool_name'],
                revision=tool['revision'], arguments=copy.deepcopy(arguments))
        try:
            approved = self.approve(context) if self.approve is not None else False
        except Exception:
            approved = False
        if approved is not True:
            raise BrokerError('integration_approval_required', 409)
        value = self._request('integration_runtime_execute', configuration_id=tool['configuration_id'], body=dict(
            expected_revision=tool['revision'], idempotency_key=key, tool_name=tool['remote_tool_name'], arguments=copy.deepcopy(arguments), approved=True))
        if value.get('runtime_available') is not True:
            raise BrokerError('integration_response_invalid', 503)
        row = self._connection(value.get('connection'), tool['configuration_id'], tool['revision'])
        execution = value.get('execution')
        if (not isinstance(execution, dict) or execution.get('id') != key or
                execution.get('status') not in ('complete', 'completed', 'pending', 'unknown', 'failed')):
            raise BrokerError('integration_response_invalid', 503)
        projected = dict(id=key, status=execution['status'])
        if execution['status'] in ('complete', 'completed') and 'result' in execution:
            projected['result'] = self._safe(execution['result'])
        return dict(zip(SCOPE_KEYS, self.scope), connection=row, execution=projected)
