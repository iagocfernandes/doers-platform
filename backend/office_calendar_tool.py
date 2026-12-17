"""Bind the native calendar capability to an authenticated Doers chat."""
from functools import cache
import json
from pathlib import Path
import re
import sqlite3

from backend.google_calendar_read import CalendarClient, ERRORS, TOOL_DESCRIPTION, TOOL_NAME, TOOL_PARAMETERS


TOOLSET = 'doers_google_calendar'
OFFICE_SESSION = re.compile(r'office_[0-9a-f]{64}')


class OfficeCalendarTool:
    def __init__(self, calendar, database):
        self.calendar = calendar
        self.database = Path(database).as_uri() + '?mode=ro'

    def actor(self, session_id):
        if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
            return None
        try:
            db = sqlite3.connect(self.database, uri=True, timeout=0.5)
            try:
                row = db.execute("""
                    SELECT c.actor FROM office_runs AS r
                    JOIN office_conversations AS c ON c.id = r.conversation
                    WHERE c.organization = ? AND c.agent = ? AND r.profile = ?
                      AND c.kind = 'chat' AND (c.purpose IS NULL OR c.purpose = 'panel_assistant')
                      AND r.native_session = ? AND r.attempts > 0 AND r.status IN ('queued', 'running')
                """, (*self.calendar.scope, session_id)).fetchone()
            finally:
                db.close()
        except sqlite3.Error:
            return None
        return row[0] if row else None

    def available(self, session_id):
        actor_id = self.actor(session_id)
        return bool(actor_id and self.calendar.available(actor_id))

    def events(self, session_id, arguments):
        actor_id = self.actor(session_id)
        if actor_id is None:
            return {'error': ERRORS['calendar_access_denied']}
        return self.calendar.events(actor_id, arguments)


@cache
def _tool():
    binding = json.loads(Path('/tenant/config/integration.json').read_text())
    scope = (binding['organization_id'], binding['agent_id'], 'default')
    return OfficeCalendarTool(CalendarClient(scope, '/tenant/sockets/integration/broker.sock'),
                              '/tenant/state/office.sqlite')


def _read(arguments, *, session_id=None, task_id=None):
    from gateway.session_context import get_session_env
    if (get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server' or
            get_session_env('HERMES_SESSION_PROFILE', '') not in ('', 'default')):
        result = {'error': ERRORS['calendar_access_denied']}
        return json.dumps(result, ensure_ascii=False)
    # Native execution supplies these fields outside the tool's argument schema.
    office_session = session_id if isinstance(session_id, str) and OFFICE_SESSION.fullmatch(session_id) else task_id
    return json.dumps(_tool().events(office_session, arguments), ensure_ascii=False)


@cache
def _register():
    from tools.registry import registry
    registry.register(TOOL_NAME, TOOLSET, {
        'name': TOOL_NAME, 'description': TOOL_DESCRIPTION, 'parameters': TOOL_PARAMETERS,
    }, _read, description=TOOL_DESCRIPTION)


def add_calendar_toolset(toolsets, session_id):
    # Always remove an explicitly configured copy. Only an eligible Doers
    # conversation can request this capability for its native API turn.
    toolsets = [name for name in toolsets if name != TOOLSET]
    if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
        return toolsets
    try:
        available = _tool().available(session_id)
    except (OSError, ValueError, KeyError):
        return toolsets
    if available:
        _register()
        toolsets.append(TOOLSET)
    return toolsets
