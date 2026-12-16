"""Serve synthetic Communication through the real panel and Unix listener on loopback.

Use a new temporary --state-dir for the browser proof.
"""

import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
from threading import Thread
from uuid import UUID

from fastapi import FastAPI
from fastapi.responses import FileResponse
import uvicorn

from backend.app import create_app
from backend.communication_service import communication_listener
from backend.communication_transport import CommunicationClient, CommunicationManifest
from backend.platform import Settings, failure
from scripts.communication_fixture import (
    CAIO, EDITOR, LIA, MARINA, NINA, OPERATOR, OTHER_AGENT,
    OTHER_HUMAN, OTHER_ORG, PILOT_ORG, seed_conversations, seed_message,
)

ROOT = Path(__file__).resolve().parents[1]
PEOPLE = (LIA, MARINA, CAIO, NINA)
HUMAN_IDS = {p.id: str(UUID(int=index + 1)) for index, p in enumerate(PEOPLE)}
SECOND_BINDING = str(UUID(int=888))
NAMES = {PILOT_ORG: 'Doers Studio', OTHER_ORG: 'Estúdio Horizonte'}


class FixtureGateway:
    def verify(self, authorization):
        if authorization != 'Bearer communication-fixture':
            raise failure(401, 'session_invalid', 'Sessão inválida.')
        return {'id': HUMAN_IDS[LIA.id]}, 'communication-fixture'

    def memberships(self, user, token, organization_id=None):
        return [{'organization_id': org, 'role': 'viewer'} for org in NAMES if organization_id in (None, org)]

    def organizations(self, user, token):
        return [{'id': org, 'name': name, 'slug': 'fixture', 'role': 'viewer'} for org, name in NAMES.items()]


def fixture_documents(state_dir):
    return {'protocol': 1, 'generation': 1, 'pilot_orgs': [PILOT_ORG, OTHER_ORG], 'routes': [
        {'organization_id': org, 'partition_id': f'fixture-{i}', 'database_path': str(state_dir / f'{i}.sqlite'),
         'socket_path': str(state_dir / f'{i}.sock'), 'service_uid': os.geteuid(),
         'allowed_peer_uids': [os.geteuid()]}
        for i, org in enumerate(NAMES, 1)
    ]}


def seed(store, org):
    store.seed_organization(name=NAMES[org], slug='fixture')
    principals = (*PEOPLE, OPERATOR, EDITOR) if org == PILOT_ORG else (OTHER_HUMAN, OTHER_AGENT)
    for principal in principals:
        if principal.agent:
            binding = SECOND_BINDING if principal == EDITOR else principal.agent.binding_id
            actor = {'kind': 'hermes', 'binding_id': binding, 'profile_id': principal.agent.profile_id, 'role': 'operator'}
        else:
            actor = {'kind': 'human', 'id': HUMAN_IDS[principal.id], 'role': 'viewer'}
        store.seed_principal(actor, principal_id=principal.id, name=principal.name)

    conversations = seed_conversations()[org]
    if org == PILOT_ORG:
        conversations.extend([
            {'id': 'canal-criacao', 'kind': 'private_channel', 'name': 'criação', 'topic': 'Revisões da equipe de criação.',
             'members': [p.display() for p in (LIA, EDITOR)], 'messages': [
                 seed_message('msg-criacao', EDITOR, '10:32', 'Os estudos da próxima campanha estão prontos para revisão.')]},
            {'id': 'canal-entregas', 'kind': 'channel', 'name': 'entregas-2025', 'archived': True,
             'topic': 'Histórico de entregas de 2025.', 'members': [LIA.display()], 'messages': []},
            {'id': 'canal-reservado', 'kind': 'private_channel', 'name': 'reservado',
             'members': [p.display() for p in (OPERATOR, EDITOR)], 'messages': [
                 seed_message('msg-reservada', EDITOR, '10:33', 'Este trecho é reservado aos dois perfis do canal.')]},
            {'id': 'canal-historico', 'kind': 'channel', 'name': 'histórico', 'members': [LIA.display()],
             'messages': [
                 seed_message(f'historico-{index}', LIA, '11:00', f'Mensagem {index:02d}',
                    replies=[seed_message(f'resposta-{reply}', LIA, '11:02', f'Resposta {reply:02d}')
                             for reply in range(52)] if index == 51 else [])
                 for index in range(52)]},
        ])
    for conversation in conversations:
        store.seed_conversation(conversation, members=[person['id'] for person in conversation['members']])

        def import_message(message, root=None):
            data = dict(message, reactions=[
                {'emoji': emoji, 'count': len(authors), 'active': False}
                for emoji, authors in message['reactions'].items()
            ])
            store.seed_message(data, conversation_id=conversation['id'], author_principal_id=message['author']['id'],
                               thread_root_id=root)
            for reply in message['replies']:
                import_message(reply, message['id'])

        for message in conversation['messages']:
            import_message(message)


@contextmanager
def partition_fixture(state_dir):
    state_dir = state_dir.resolve()
    manifest_file = state_dir / 'routes.json'
    with manifest_file.open('x') as stream:
        json.dump(fixture_documents(state_dir), stream)
    manifest = CommunicationManifest(manifest_file)
    client = CommunicationClient(manifest)
    with ExitStack() as stack:
        for route in manifest.load().routes:
            server = stack.enter_context(communication_listener(
                CommunicationManifest(manifest_file), route, prepare=lambda store: seed(store, route.organization_id)))
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.1})
            thread.start()
            stack.callback(thread.join)
            stack.callback(server.shutdown)
        panel = create_app(settings=Settings(mode='supabase'), gateway=FixtureGateway(), communication=client)
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @app.get('/')
        def shell():
            return FileResponse(ROOT / 'tests' / 'communication.fixture.html', headers={'Cache-Control': 'no-store'})

        app.mount('/', panel)
        yield app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--state-dir', type=Path, required=True)
    options = parser.parse_args()
    os.umask(0o077)
    with partition_fixture(options.state_dir) as app:
        uvicorn.run(app, host='127.0.0.1', port=options.port, access_log=False)


if __name__ == '__main__':
    main()
