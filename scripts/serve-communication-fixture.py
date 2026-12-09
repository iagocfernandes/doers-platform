#!/usr/bin/env python3
"""Run the wave 01 Communication fixture with disposable data on loopback."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.platform import failure
from scripts.communication_fixture import CommunicationFixture


def create_fixture_app(fixture=None):
    fixture = fixture if fixture is not None else CommunicationFixture()
    app = FastAPI(title='Doers · Comunicação (fixture)', docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost', '127.0.0.1', '[::1]'])

    @app.middleware('http')
    async def prevent_stale_data(request, call_next):
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.get('/')
    def shell():
        return FileResponse(ROOT / 'tests' / 'communication.fixture.html')

    @app.get('/api/organizations')
    def organizations():
        return fixture.organizations()

    @app.get('/api/communication/context')
    def communication_context(organization_id: str | None = None):
        return fixture.human_context(organization_id)

    @app.post('/api/communication/commands/{operation}')
    async def communication_command(operation: str, request: Request, organization_id: str | None = None):
        origin = request.headers.get('origin')
        if request.headers.get('sec-fetch-site') == 'cross-site' or (origin and origin != str(request.base_url).rstrip('/')):
            raise failure(403, 'same_origin_required', 'Abra a fixture no mesmo endereço da interface.')
        arguments = None
        if request.headers.get('content-type', '').split(';', 1)[0] == 'application/json':
            try:
                arguments = await request.json()
            except ValueError:
                pass
        return fixture.human_command(organization_id, operation, arguments)

    @app.api_route('/api/{path:path}', methods=['GET', 'HEAD', 'POST'])
    def unknown_api(path: str):
        return JSONResponse({'detail': {'code': 'not_found', 'message': 'Recurso fora da fixture.'}}, status_code=404)

    app.mount('/', StaticFiles(directory=ROOT / 'dist'), name='assets')
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    options = parser.parse_args()
    uvicorn.run(create_fixture_app(), host='127.0.0.1', port=options.port)
