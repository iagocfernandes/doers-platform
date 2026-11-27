"""Bounded Slack Events API receiver; Office repeats authentication before dispatch."""
import argparse
import json
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from backend.operations import BrokerError, OperationClient
from backend.slack_team_channels import MAX_EVENT_BYTES, _slack_id, verify_slack_signature


def _config(value):
    if not isinstance(value, dict) or set(value) != {
            'organization_id', 'agent_id', 'app_id', 'team_id',
            'signing_secret', 'office_socket'}:
        raise ValueError('Invalid Slack ingress configuration')
    try:
        organization = str(UUID(value['organization_id']))
        agent = str(UUID(value['agent_id']))
        app, team = _slack_id(value['app_id']), _slack_id(value['team_id'])
    except (ValueError, TypeError, AttributeError, BrokerError):
        raise ValueError('Invalid Slack ingress configuration') from None
    secret, socket = value['signing_secret'], value['office_socket']
    if (not isinstance(secret, str) or not 16 <= len(secret) <= 256 or
            any(ord(character) < 33 or ord(character) > 126 for character in secret) or
            not isinstance(socket, str) or not socket.startswith('/') or len(socket) > 4096):
        raise ValueError('Invalid Slack ingress configuration')
    return organization, agent, app, team, secret, socket


async def _bounded_body(request):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_EVENT_BYTES:
            raise BrokerError('slack_event_too_large', 413)
    try:
        return bytes(body).decode('utf-8')
    except UnicodeDecodeError:
        raise BrokerError('invalid_slack_event', 400) from None


def create_app(config, office=None):
    organization, agent, app_id, team_id, secret, socket = _config(config)
    office = office or OperationClient(socket)
    application = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @application.post('/slack/events')
    async def slack_events(request: Request):
        try:
            raw_body = await _bounded_body(request)
            timestamp = request.headers.get('x-slack-request-timestamp', '')
            signature = request.headers.get('x-slack-signature', '')
            verify_slack_signature(raw_body, timestamp, signature, secret)
            payload = json.loads(raw_body)
            if not isinstance(payload, dict):
                raise BrokerError('invalid_slack_event', 400)
            envelope_type = payload.get('type')
            if envelope_type == 'url_verification':
                challenge = payload.get('challenge')
                if (not isinstance(challenge, str) or not 1 <= len(challenge) <= 512 or
                        any(ord(character) < 32 or ord(character) > 126 for character in challenge)):
                    raise BrokerError('invalid_slack_event', 400)
                return PlainTextResponse(challenge)
            if (envelope_type != 'event_callback' or payload.get('api_app_id') != app_id or
                    payload.get('team_id') != team_id):
                raise BrokerError('slack_app_forbidden', 403)
            await run_in_threadpool(
                office.request, 'slack_event_ingest', organization, agent,
                raw_body=raw_body, timestamp=timestamp, signature=signature)
            return JSONResponse({'ok': True})
        except json.JSONDecodeError:
            return JSONResponse({'error': 'invalid_slack_event'}, status_code=400)
        except BrokerError as error:
            return JSONResponse({'error': error.code}, status_code=error.status)

    return application


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8662)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    application = create_app(config)
    import uvicorn
    uvicorn.run(application, host=args.host, port=args.port, access_log=False)


if __name__ == '__main__':
    main()
