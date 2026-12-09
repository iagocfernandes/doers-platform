"""Disposable Communication data and commands for the wave 01 fixture."""

from copy import deepcopy
from dataclasses import dataclass
from threading import Lock
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.communication_gate import communication_pilot_enabled, require_communication_pilot
from backend.platform import failure


PILOT_ORG = '10000000-0000-4000-8000-000000000001'
OTHER_ORG = '10000000-0000-4000-8000-000000000002'
BINDING_ID = '20000000-0000-4000-8000-000000000001'
OTHER_BINDING_ID = '20000000-0000-4000-8000-000000000002'


@dataclass(frozen=True)
class AgentIdentity:
    organization_id: str
    binding_id: str
    profile_id: str


@dataclass(frozen=True, eq=False)
class AgentSession:
    agent: AgentIdentity


@dataclass(frozen=True)
class Principal:
    organization_id: str
    id: str
    name: str
    agent: AgentIdentity | None = None

    def display(self):
        return {'id': self.id, 'name': self.name}


LIA = Principal(PILOT_ORG, 'pessoa-lia', 'Lia Martins')
MARINA = Principal(PILOT_ORG, 'pessoa-marina', 'Marina Lopes')
CAIO = Principal(PILOT_ORG, 'pessoa-caio', 'Caio Mendes')
NINA = Principal(PILOT_ORG, 'pessoa-nina', 'Nina Freitas')
OPERATOR = Principal(PILOT_ORG, 'perfil-operacoes', 'Ari', AgentIdentity(PILOT_ORG, BINDING_ID, 'operacoes'))
EDITOR = Principal(PILOT_ORG, 'perfil-editorial', 'Ari', AgentIdentity(PILOT_ORG, BINDING_ID, 'editorial'))
OTHER_HUMAN = Principal(OTHER_ORG, 'pessoa-lia', 'Lia Martins')
OTHER_AGENT = Principal(OTHER_ORG, 'perfil-operacoes', 'Ari', AgentIdentity(OTHER_ORG, OTHER_BINDING_ID, 'operacoes'))


def seed_message(id, author, time, text, *, mention=False, replies=(), reactions=None, day='Hoje'):
    return {'id': id, 'author': author.display(), 'time': time, 'text': text, 'day': day, 'mention': mention,
            'revision': 1, 'replies': list(replies), 'reactions': reactions or {}}


def seed_conversations():
    product_team = [LIA, MARINA, CAIO, EDITOR]
    general_team = [LIA, MARINA, NINA, CAIO, OPERATOR, EDITOR]
    general_messages = [
        seed_message('msg-boas-vindas', NINA, '08:40', 'Bom dia, equipe! Como foi a rodada de ontem?'),
        seed_message('msg-retrospectiva', CAIO, '08:44', 'Deixei as três decisões do encontro no nosso documento de trabalho.'),
        seed_message('msg-identidade', MARINA, '08:51', 'Atualizei os exemplos de identidade que vamos mostrar na sexta.'),
        seed_message('msg-pauta', LIA, '08:57', 'Vou separar um tempo hoje para revisar a pauta da apresentação.'),
        seed_message('msg-roteiro', MARINA, '09:20',
                     '@Lia Martins, deixei a primeira versão do roteiro da apresentação pronta para revisão. '
                     'Você consegue olhar a abertura hoje de manhã?', mention=True,
                     replies=[
                         seed_message('msg-revisao', LIA, '09:24', 'Sim, vou conferir a abertura antes das dez.'),
                         seed_message('msg-contexto', CAIO, '09:27', 'O exemplo da primeira tela também pode entrar na abertura.'),
                         seed_message('msg-versao', MARINA, '09:31', 'Boa! Deixei esse exemplo na segunda página para facilitar.'),
                     ], reactions={'👍': {CAIO.id, NINA.id}}),
        seed_message('msg-agenda', NINA, '09:33', 'O ensaio está agendado para quinta às 14h.'),
        seed_message('msg-duracao', CAIO, '09:40', 'Vamos testar a sequência com a duração de 20 minutos.'),
        seed_message('msg-capa', LIA, '09:45', 'A capa está aprovada. Deixei um comentário sobre o título.'),
        seed_message('msg-anotacoes', MARINA, '09:48', 'Vou trazer as anotações da entrevista para a próxima revisão.'),
        seed_message('msg-layout', NINA, '10:00', 'Podem me marcar na thread se precisarem ajustar algum quadro.'),
        seed_message('msg-teste', CAIO, '10:04', 'Reservei o aparelho de teste para a revisão do fluxo mobile.'),
        seed_message('msg-proximo', MARINA, '10:12', 'Quando a abertura estiver pronta, eu confiro a transição para a demo.'),
    ]
    return {
        PILOT_ORG: [
            {'id': 'canal-produto', 'kind': 'channel', 'name': 'produto', 'revision': 1,
             'topic': 'Planejamento, decisões e revisões de produto.', 'members': [p.display() for p in product_team],
             'messages': [
                 seed_message('msg-planejamento', CAIO, '09:16', 'Atualizei as prioridades da semana. A navegação está no topo.'),
                 seed_message('msg-referencias', MARINA, '09:28', 'Separei duas referências para discutir na revisão de hoje.'),
                 seed_message('msg-prioridade', LIA, '09:35', 'Vamos validar o fluxo completo em desktop e no celular.'),
             ]},
            {'id': 'canal-geral', 'kind': 'channel', 'name': 'geral', 'revision': 1,
             'topic': 'Combinados, anúncios e conversas da equipe.', 'members': [p.display() for p in general_team],
             'unread_from': 'msg-roteiro', 'mention_count': 1, 'messages': general_messages},
            {'id': 'dm-marina', 'kind': 'dm', 'name': MARINA.name, 'revision': 1, 'topic': 'Conversa direta',
             'members': [LIA.display(), MARINA.display()], 'messages': [
                 seed_message('msg-direta', MARINA, '08:55', 'Oi, Lia! Quando puder, quero combinar a pauta da revisão de hoje.'),
             ]},
        ],
        OTHER_ORG: [
            {'id': 'canal-geral', 'kind': 'channel', 'name': 'geral', 'revision': 1,
             'topic': 'Combinados do Estúdio Horizonte.', 'members': [OTHER_HUMAN.display(), OTHER_AGENT.display()],
             'messages': [seed_message('msg-roteiro', OTHER_HUMAN, '09:00', 'O encontro do Horizonte está confirmado.')]},
        ],
    }


class FixtureModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


Identifier = Annotated[str, Field(min_length=1, max_length=128, pattern=r'^\S+$')]


class Version(FixtureModel):
    id: Identifier
    revision: Annotated[int, Field(ge=1)]


class Preconditions(FixtureModel):
    conversation: Version
    root: Version | None = None
    message: Version | None = None


class Target(FixtureModel):
    conversation_id: Identifier
    message_id: Identifier | None = None
    root_id: Identifier | None = None


class Command(FixtureModel):
    target: Target
    payload: dict
    expected_revision: Preconditions
    idempotency_key: Identifier


class TextPayload(FixtureModel):
    text: Annotated[str, Field(min_length=1, max_length=4000)]


class ReactionPayload(FixtureModel):
    emoji: Annotated[str, Field(min_length=1, max_length=16, pattern=r'^\S+$')]
    active: bool


COMMAND_PAYLOADS = {'message.post': TextPayload, 'thread.reply': TextPayload, 'reaction.set': ReactionPayload}


def unavailable():
    return failure(404, 'not_found', 'Recurso não disponível para esta conta.')


def invalid_command():
    return failure(422, 'invalid_command', 'Confira o destino, o conteúdo e as revisões da alteração.')


def revision_of(resource):
    return Version(id=resource['id'], revision=resource['revision'])


def project_message(message, actor):
    return dict(message, mention=message['mention'] and actor == LIA,
                replies=[project_message(reply, actor) for reply in message['replies']],
                reactions=[{'emoji': emoji, 'count': len(members), 'active': actor.id in members}
                           for emoji, members in message['reactions'].items() if members])


class CommunicationFixture:
    def __init__(self):
        self._lock = Lock()
        self._organizations = {
            PILOT_ORG: {'id': PILOT_ORG, 'name': 'Doers Studio', 'slug': 'org-piloto', 'role': 'owner'},
            OTHER_ORG: {'id': OTHER_ORG, 'name': 'Estúdio Horizonte', 'slug': 'org-bloqueada', 'role': 'owner'},
        }
        self._people = {p.organization_id: p for p in (LIA, OTHER_HUMAN)}
        self._agents = {p.agent: p for p in (OPERATOR, EDITOR, OTHER_AGENT)}
        self._sessions = {}
        self._conversations = seed_conversations()
        self._receipts = {}
        self.audit = []

    def organizations(self):
        return {'organizations': [dict(org, communication_pilot=communication_pilot_enabled(org['id'], default=PILOT_ORG))
                                  for org in self._organizations.values()]}

    def human_context(self, organization_id):
        return self._read(self._human(organization_id))

    def human_command(self, organization_id, operation, arguments):
        return self._execute(self._human(organization_id), operation, arguments)

    def open_agent_session(self, identity):
        """Issue an in-process session to the fixture harness for a seeded tuple."""
        actor = self._agents.get(identity)
        if actor is None:
            raise unavailable()
        session = AgentSession(identity)
        self._sessions[session] = actor
        return session

    def invoke_chat_tool(self, session, tool_name, arguments):
        """In-process tool entry receiving a session from the synthetic harness."""
        actor = self._sessions.get(session) if isinstance(session, AgentSession) else None
        if actor is None:
            raise unavailable()
        self._require_pilot(actor)
        if tool_name == 'doers_chat_query' and arguments == {'operation': 'context.get'}:
            return self._read(actor)
        if tool_name == 'doers_chat_execute' and isinstance(arguments, dict):
            operation = arguments.get('operation')
            return self._execute(actor, operation, {key: value for key, value in arguments.items() if key != 'operation'})
        raise unavailable()

    def _human(self, organization_id):
        if not organization_id:
            raise failure(400, 'organization_required', 'Escolha um espaço para abrir Comunicação.')
        actor = self._people.get(organization_id)
        if actor is None:
            raise unavailable()
        return actor

    def _require_pilot(self, actor):
        require_communication_pilot(actor.organization_id, default=PILOT_ORG)

    def _visible_conversations(self, actor):
        return [conversation for conversation in self._conversations[actor.organization_id]
                if actor.id in {member['id'] for member in conversation['members']}]

    def _snapshot(self, actor):
        conversations = []
        recipients = {}
        profiles = {principal.id: identity.profile_id for identity, principal in self._agents.items()
                    if identity.organization_id == actor.organization_id}
        for conversation in self._visible_conversations(actor):
            for member in conversation['members']:
                member_id = member['id']
                if member_id != actor.id:
                    profile = profiles.get(member_id)
                    recipients[member_id] = dict(member, name=f"{member['name']} ({profile})" if profile else member['name'])
            projected = dict(conversation, messages=[project_message(msg, actor) for msg in conversation['messages']])
            if actor != LIA:
                projected.pop('unread_from', None)
                projected.pop('mention_count', None)
            conversations.append(projected)
        return deepcopy({'organization': self._organizations[actor.organization_id], 'actor': actor.display(),
                         'conversations': conversations, 'recipients': list(recipients.values())})

    def _read(self, actor):
        with self._lock:
            self._require_pilot(actor)
            return self._snapshot(actor)

    def _target(self, actor, target):
        conversation = next((c for c in self._visible_conversations(actor) if c['id'] == target.conversation_id), None)
        if conversation is None:
            raise unavailable()
        if target.message_id is None:
            if target.root_id is not None:
                raise invalid_command()
            return conversation, None, None
        for root in conversation['messages']:
            if target.root_id is not None and root['id'] != target.root_id:
                continue
            if root['id'] == target.message_id:
                return conversation, root, root
            for reply in root['replies']:
                if reply['id'] == target.message_id:
                    return conversation, root, reply
        raise unavailable()

    def _validate_revisions(self, operation, supplied, conversation, root, message):
        expected = Preconditions(conversation=revision_of(conversation))
        if operation == 'thread.reply' and root is not None and root is message:
            expected.root = revision_of(root)
        elif operation == 'reaction.set' and message is not None:
            expected.message = revision_of(message)
            if root is not message or supplied.root is not None:
                expected.root = revision_of(root)
        elif operation != 'message.post' or message is not None:
            raise invalid_command()
        if (expected.root and supplied.root is None) or (expected.message and supplied.message is None):
            raise invalid_command()
        if supplied != expected:
            raise failure(409, 'revision_conflict', 'A atualização usa uma revisão diferente do destino atual.')

    def _apply(self, actor, operation, conversation, root, message, payload):
        if operation == 'reaction.set':
            members = message['reactions'].setdefault(payload.emoji, set())
            if payload.active:
                members.add(actor.id)
            else:
                members.discard(actor.id)
                if not members:
                    message['reactions'].pop(payload.emoji)
            return message['id']
        messages = conversation['messages'] if operation == 'message.post' else root['replies']
        posted = seed_message(str(uuid4()), actor, '10:15', payload.text)
        messages.append(posted)
        return posted['id']

    def _execute(self, actor, operation, arguments):
        with self._lock:
            self._require_pilot(actor)
            if not isinstance(operation, str) or operation not in COMMAND_PAYLOADS:
                raise unavailable()
            try:
                command = Command.model_validate(arguments)
                payload = COMMAND_PAYLOADS[operation].model_validate(command.payload)
            except ValidationError:
                raise invalid_command() from None
            if isinstance(payload, TextPayload) and not payload.text.strip():
                raise invalid_command()
            conversation, root, message = self._target(actor, command.target)
            receipt_key = (actor, command.idempotency_key)
            fingerprint = (operation, command.target.model_dump_json(), payload.model_dump_json(),
                           command.expected_revision.model_dump_json())
            if receipt_key in self._receipts:
                if self._receipts[receipt_key] != fingerprint:
                    raise failure(409, 'idempotency_conflict', 'Esta chave já foi usada para outra alteração.')
                return self._snapshot(actor)
            self._validate_revisions(operation, command.expected_revision, conversation, root, message)
            effect_id = self._apply(actor, operation, conversation, root, message, payload)
            self._receipts[receipt_key] = fingerprint
            self.audit.append({'organization_id': actor.organization_id, 'actor_id': actor.id,
                               'binding_id': actor.agent.binding_id if actor.agent else None,
                               'profile_id': actor.agent.profile_id if actor.agent else None,
                               'operation': operation, 'conversation_id': conversation['id'], 'effect_id': effect_id})
            return self._snapshot(actor)
