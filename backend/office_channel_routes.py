"""Company channels in the panel. The session decides who reads and writes; Office keeps the posts."""
from typing import Optional

from fastapi import HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from backend.operations import BrokerError
from backend.platform import canonical_id, failure

BASE = '/api/agents/{agent_id}/office/channels'
MAX_SEQ = 2 ** 53


def register_channel_routes(app, *, agent_context, member_role, scoped_capabilities, office_invoke, work_members, agent_directory, media_stream):
    async def fields(request, allowed, required):
        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            data = None
        if not isinstance(data, dict) or not required <= set(data) or set(data) - allowed:
            raise failure(400, 'invalid_change', 'Confira os dados enviados.')
        return data

    def answer(name, who, **kwargs):
        user, _, org_id, scoped_id, role = who
        return scoped_capabilities(office_invoke('office_channel_' + name, user, org_id, scoped_id, role=role, **kwargs), role, org_id, scoped_id)

    def caller(request, organization_id, agent_id, write):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id, write)
        return user, token, org_id, scoped_id, member_role(user, token, org_id)

    async def change(name, agent_id, request, organization_id, allowed, required, *, write=True, work=answer, **ids):
        # Who asks is settled before anything they sent is looked at.
        who = await run_in_threadpool(caller, request, organization_id, agent_id, write)
        body = await fields(request, allowed, required)
        ids = {key: canonical_id(value) for key, value in ids.items()}
        return await run_in_threadpool(work, name, who, **ids, **({} if name == 'remove' else {'body': body}))

    def publish(name, who, channel_id, body):
        user, token, org_id, scoped_id, _ = who
        options = {}
        try:
            options['author_name'] = next((member['name'] for member in work_members(user, token, org_id) if member['id'] == user['id']), None)
        except HTTPException as exc:
            # Names are a convenience: a message does not wait for the directory.
            if exc.status_code < 500:
                raise
        if body.get('mentions'):
            try:
                entry = agent_directory(org_id, [{'id': scoped_id, 'name': ''}])[0]
                options['profile_names'] = {profile['id']: profile['name'] for profile in entry['profiles']}
            except (BrokerError, HTTPException, LookupError):
                pass
        return answer(name, who, channel_id=channel_id, body=body, **options)

    @app.get(BASE)
    def channels(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return answer('list', caller(request, organization_id, agent_id, False))

    @app.post(BASE)
    async def channel_create(agent_id: str, request: Request, organization_id: Optional[str] = None):
        named = {'name', 'idempotency_key'}
        return await change('create', agent_id, request, organization_id, named, named)

    @app.get(BASE + '/{channel_id}')
    def channel(agent_id: str, channel_id: str, request: Request, organization_id: Optional[str] = None,
                before: Optional[int] = Query(default=None, ge=1, le=MAX_SEQ), thread: Optional[str] = None,
                thread_before: Optional[int] = Query(default=None, ge=1, le=MAX_SEQ)):
        who = caller(request, organization_id, agent_id, False)
        options = {'before': before, 'thread_id': canonical_id(thread) if thread else None, 'thread_before': thread_before}
        return answer('get', who, channel_id=canonical_id(channel_id), **{key: value for key, value in options.items() if value is not None})

    @app.patch(BASE + '/{channel_id}')
    async def channel_update(agent_id: str, channel_id: str, request: Request, organization_id: Optional[str] = None):
        return await change('update', agent_id, request, organization_id, {'name', 'archived'}, set(), channel_id=channel_id)

    # Marking as read is the reader's own state, so whoever only reads may do it.
    @app.post(BASE + '/{channel_id}/read')
    async def channel_read(agent_id: str, channel_id: str, request: Request, organization_id: Optional[str] = None):
        return await change('read', agent_id, request, organization_id, {'seq', 'thread_id'}, {'seq'}, write=False, channel_id=channel_id)

    @app.post(BASE + '/{channel_id}/posts')
    async def channel_post(agent_id: str, channel_id: str, request: Request, organization_id: Optional[str] = None):
        return await change('post', agent_id, request, organization_id, {'text', 'mentions', 'thread_id', 'attachment_ids', 'answer', 'idempotency_key'},
                            {'idempotency_key'}, work=publish, channel_id=channel_id)

    # Whoever reads the channel opens its files, no matter who sent them.
    @app.get(BASE + '/{channel_id}/files/{attachment_id}/content')
    def channel_file(agent_id: str, channel_id: str, attachment_id: str, request: Request, organization_id: Optional[str] = None):
        user, _, org_id, scoped_id, role = caller(request, organization_id, agent_id, False)
        return media_stream('office_channel_file', user, org_id, scoped_id, canonical_id(attachment_id), channel_id=canonical_id(channel_id), role=role)

    @app.post(BASE + '/{channel_id}/posts/{post_id}/remove')
    async def channel_post_remove(agent_id: str, channel_id: str, post_id: str, request: Request, organization_id: Optional[str] = None):
        return await change('remove', agent_id, request, organization_id, set(), set(), channel_id=channel_id, post_id=post_id)

    @app.post(BASE + '/{channel_id}/runs/{run_id}/stop')
    async def channel_stop(agent_id: str, channel_id: str, run_id: str, request: Request, organization_id: Optional[str] = None):
        return await change('stop', agent_id, request, organization_id, set(), set(), channel_id=channel_id, run_id=run_id)

    @app.post(BASE + '/{channel_id}/runs/{run_id}/approval')
    async def channel_approval(agent_id: str, channel_id: str, run_id: str, request: Request, organization_id: Optional[str] = None):
        choice = {'choice', 'request_id'}
        return await change('approval', agent_id, request, organization_id, choice, choice, channel_id=channel_id, run_id=run_id)

    # Routines that publish here. The routine itself lives in the agent; Office keeps where it may publish.
    @app.post(BASE + '/{channel_id}/routines')
    async def channel_routine_create(agent_id: str, channel_id: str, request: Request, organization_id: Optional[str] = None):
        given = {'profile_id', 'name', 'prompt', 'schedule', 'idempotency_key'}
        return await change('routine_create', agent_id, request, organization_id, given, given, channel_id=channel_id)

    @app.post(BASE + '/{channel_id}/routines/{routine_id}')
    async def channel_routine_update(agent_id: str, channel_id: str, routine_id: str, request: Request, organization_id: Optional[str] = None):
        given = {'revision', 'idempotency_key'}
        return await change('routine_update', agent_id, request, organization_id, given | {'enabled', 'name', 'prompt', 'schedule', 'channel_id'}, given,
                            channel_id=channel_id, routine_id=routine_id)

    @app.post(BASE + '/{channel_id}/routines/{routine_id}/run')
    async def channel_routine_run(agent_id: str, channel_id: str, routine_id: str, request: Request, organization_id: Optional[str] = None):
        return await change('routine_run', agent_id, request, organization_id, {'idempotency_key'}, {'idempotency_key'}, channel_id=channel_id, routine_id=routine_id)

    @app.post(BASE + '/{channel_id}/routines/{routine_id}/remove')
    async def channel_routine_remove(agent_id: str, channel_id: str, routine_id: str, request: Request, organization_id: Optional[str] = None):
        return await change('routine_remove', agent_id, request, organization_id, {'idempotency_key'}, {'idempotency_key'}, channel_id=channel_id, routine_id=routine_id)

    TESTS = '/api/agents/{agent_id}/office/channel-routine-tests'

    @app.post(TESTS)
    async def channel_routine_test(agent_id: str, request: Request, organization_id: Optional[str] = None):
        given = {'profile_id', 'prompt', 'idempotency_key'}
        return await change('routine_test', agent_id, request, organization_id, given, given)

    @app.get(TESTS + '/{test_id}')
    def channel_routine_test_result(agent_id: str, test_id: str, request: Request, organization_id: Optional[str] = None):
        return answer('routine_test_get', caller(request, organization_id, agent_id, False), test_id=canonical_id(test_id))
