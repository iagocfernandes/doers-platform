"""Authenticated panel routes for the native Communication read slice."""

import asyncio
from functools import partial

import anyio
from fastapi import Query, Request

from backend.communication_transport import chat_error
from backend.platform import canonical_id, failure

CURSOR_LIMIT = 2048
ID_LIMIT = 128


def register_communication_routes(app, identity, gateway, client):
    def require_actor(request, organization_id):
        user, token = identity(request)
        if not organization_id:
            raise failure(400, 'organization_required', 'Escolha um espaço para abrir Comunicação.')
        org = canonical_id(organization_id)
        roles = {row.get('role') for row in gateway.memberships(user, token, org) if row.get('organization_id') == org}
        role = next((role for role in ('owner', 'operator', 'viewer') if role in roles), None)
        if not role:
            raise chat_error('not_found')
        return org, {'kind': 'human', 'id': canonical_id(user['id']), 'role': role}

    def read(request, organization_id, operation, **args):
        def current_actor():
            return require_actor(request, organization_id)[1]

        org, actor = require_actor(request, organization_id)
        return client.request(org, actor, operation, revalidate=current_actor, **args)

    @app.get('/api/communication/context')
    def context(request: Request, organization_id: str | None = None):
        return read(request, organization_id, 'chat_context')

    @app.get('/api/communication/events')
    async def events(request: Request, cursor: str = Query(min_length=1, max_length=CURSOR_LIMIT),
                     organization_id: str | None = None):
        try:
            async with asyncio.timeout(15):
                return await anyio.to_thread.run_sync(
                    partial(read, request, organization_id, 'chat_events', cursor=cursor), abandon_on_cancel=True)
        except TimeoutError:
            raise chat_error('transport_unavailable') from None

    @app.get('/api/communication/channels')
    def channels(request: Request, organization_id: str | None = None,
                 cursor: str | None = Query(default=None, max_length=CURSOR_LIMIT),
                 limit: int = Query(default=100, ge=1, le=100)):
        return read(request, organization_id, 'chat_list_channels', cursor=cursor, limit=limit)

    @app.get('/api/communication/conversations/{conversation_id}/messages')
    def messages(request: Request, conversation_id: str, organization_id: str | None = None,
                 cursor: str | None = Query(default=None, max_length=CURSOR_LIMIT),
                 thread_id: str | None = Query(default=None, max_length=ID_LIMIT),
                 order: str = 'oldest', anchor_id: str | None = Query(default=None, max_length=ID_LIMIT),
                 limit: int = Query(default=50, ge=1, le=100)):
        target = {'conversation_id': conversation_id}
        if thread_id is not None:
            target['thread_id'] = thread_id
        return read(request, organization_id, 'chat_read_messages', target=target, cursor=cursor, limit=limit,
                    order=order, anchor_id=anchor_id)

    @app.get('/api/communication/conversations/{conversation_id}/members')
    def members(request: Request, conversation_id: str, organization_id: str | None = None,
                cursor: str | None = Query(default=None, max_length=CURSOR_LIMIT),
                limit: int = Query(default=50, ge=1, le=100)):
        return read(request, organization_id, 'chat_list_members', target={'conversation_id': conversation_id},
                    cursor=cursor, limit=limit)
