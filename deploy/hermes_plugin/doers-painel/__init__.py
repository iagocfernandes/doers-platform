"""Aplicativos conectados e Espaço de trabalho do painel da Doers, como plugin nativo do Hermes.

O plugin não decide quem pode consultar. Ele só leva o pedido, com a identidade da
conversa dada pelo Hermes, ao serviço da Doers, que confere a pessoa e a conexão a
cada chamada. Na conversa do painel esse serviço é o Office; no privado do WhatsApp,
o relay do Steve. Em qualquer outro lugar a ferramenta recusa.

O Espaço de trabalho só existe no painel, em conversas e canais. As ações, os parâmetros e as
mensagens dele vêm do serviço: uma ação nova não exige trocar o plugin no agente. O mesmo vale
para os aplicativos conectados.

Apagar, movimentar dinheiro e enviar para fora esperam um "sim". O serviço escreve o que será
feito e devolve um código. O plugin não entrega nenhum dos dois ao agente: põe o texto no fim da
resposta, onde a pessoa lê, e só na mensagem seguinte dela o código vale.
"""
from collections import OrderedDict
import hashlib
import inspect
import json
import mimetypes
import os
from pathlib import Path
import re
import socket
from threading import Lock
import urllib.request

NAME, WORKSPACE, APPS = 'doers_consultas', 'doers_espaco_de_trabalho', 'doers_aplicativos'
TOOLSET = 'doers_painel'
PLATFORMS = ('api_server', 'whatsapp')
PANEL_SOCKET, WHATSAPP_SOCKET = 'DOERS_OFFICE_TOOLS_SOCKET', 'DOERS_CHIEF_WHATSAPP_SOCKET'
OFFICE_SESSION = re.compile(r'office_[0-9a-f]{64}')
PN = re.compile(r'[1-9][0-9]{6,14}@s\.whatsapp\.net')
LID = re.compile(r'[0-9]{4,40}@lid')
# O adaptador do WhatsApp põe esta marca no texto digitado no próprio número do agente.
ECHO = '[owner reply]'
MAX_REQUEST, MAX_WORKSPACE_REQUEST, MAX_RESPONSE, MAX_MESSAGES = 16384, 393216, 2 * 1024 * 1024, 256
UNAVAILABLE = 'Esta consulta não está disponível nesta conversa. Confira a conexão em Integrações.'
ERRORS = {
    'invalid_change': 'Confira os parâmetros da consulta.',
    'integration_authorization_required': 'Confira as permissões de leitura da conta em Integrações.',
    'calendar_authorization_required': 'Confira a autorização de leitura do Google Agenda em Integrações.',
    'member_access_revoked': 'Quem fez este pedido não tem mais acesso para usar esta ferramenta.',
    'member_access_unavailable': 'Não foi possível confirmar o acesso de quem fez este pedido. Tente novamente.',
    'integration_upstream_unavailable': 'O serviço conectado não respondeu à consulta. Tente novamente.',
}
SCHEMA = {
    'name': NAME,
    'description': (
        'Consulta, só para leitura, as contas que a pessoa conectou no painel da Doers: Gmail, Google Agenda, Drive, '
        'Planilhas, Slack, Notion, GitHub, ClickUp e HubSpot. Chame sem parâmetros para ver as consultas liberadas '
        'nesta conversa e os parâmetros de cada uma. Depois chame com "consulta" e "parametros".'),
    'parameters': {'type': 'object', 'additionalProperties': False, 'properties': {
        'consulta': {'type': 'string', 'description': 'Nome de uma consulta liberada. Omita para ver a lista.'},
        'parametros': {'type': 'object', 'description': 'Parâmetros da consulta, como descritos na lista.'}}},
}

WORKSPACE_UNAVAILABLE = 'O Espaço de trabalho não está disponível nesta conversa. Ele funciona nas conversas e nos canais do painel da Doers.'
# Sem resposta, o item pode ter sido criado. O serviço reconhece a mesma chamada no mesmo pedido.
AGAIN = 'O painel não respondeu a tempo. Repita uma vez exatamente a mesma chamada: ela não cria nada duas vezes. Se falhar de novo, conte à pessoa que pode ter ficado pela metade.'
WORKSPACE_ERRORS = {'too_large': 'O pedido é grande demais. Divida em partes.', 'no_answer': AGAIN, 'broker_unavailable': AGAIN}
WORKSPACE_SCHEMA = {
    'name': WORKSPACE,
    'description': (
        'Espaço de trabalho da empresa no painel da Doers: páginas, bases de dados e tarefas internas, que não são as do Notion externo. '
        'Procura, lê e cria páginas e bases, com o acesso de quem fez o pedido. Chame sem parâmetros para ver as ações e os campos de cada uma. '
        'Depois chame com "acao" e "parametros".'),
    'parameters': {'type': 'object', 'additionalProperties': False, 'properties': {
        'acao': {'type': 'string', 'description': 'Nome de uma ação, como procurar, ler ou criar_pagina. Omita para ver todas.'},
        'parametros': {'type': 'object', 'description': 'Campos da ação, como descritos na lista.'}}},
}

APPS_UNAVAILABLE = 'Os aplicativos conectados não estão disponíveis nesta conversa. Eles funcionam nas conversas diretas do painel da Doers e no WhatsApp do titular.'
APPS_NO_ANSWER = 'O serviço não respondeu a tempo. Se era uma mudança, ela pode ter sido feita: confira no aplicativo antes de repetir e conte isso à pessoa.'
APPS_ERRORS = {
    'invalid_change': 'O pedido não foi aceito e nada foi feito. Confira "acao" e "parametros".',
    'too_large': 'O pedido é grande demais. Divida em partes.', 'no_answer': APPS_NO_ANSWER, 'broker_unavailable': APPS_NO_ANSWER,
    'integration_upstream_unavailable': APPS_NO_ANSWER, 'integration_response_invalid': APPS_NO_ANSWER, 'response_too_large': APPS_NO_ANSWER,
    'member_access_revoked': ERRORS['member_access_revoked'], 'member_access_unavailable': ERRORS['member_access_unavailable'],
    'integration_unavailable': 'As integrações deste agente não estão configuradas.',
    'file': 'Este arquivo não pode ser enviado. Use o caminho completo de um arquivo de até 25 MB que você criou ou recebeu nesta conversa.',
    'upload': 'O envio do arquivo falhou. Tente de novo em instantes.',
}
APPS_SCHEMA = {
    'name': APPS,
    'description': (
        'Usa os aplicativos que a pessoa conectou no painel da Doers, como Gmail, Google Agenda, Drive, Planilhas, Slack, Notion, HubSpot, ClickUp, GitHub '
        'e centenas de outros: ler, criar, editar, enviar e apagar. Chame sem parâmetros para ver o que está conectado. Depois use "acao": procurar acha a '
        'ação certa, executar faz, confirmar conclui o que esperava o sim da pessoa. Use sempre que o pedido envolver um aplicativo externo.'),
    'parameters': {'type': 'object', 'additionalProperties': False, 'properties': {
        'acao': {'type': 'string', 'description': 'procurar, detalhes, executar, confirmar ou anexar. Omita para ver os aplicativos e os campos de cada ação.'},
        'parametros': {'type': 'object', 'description': 'Campos da ação, como descritos na lista.'}}},
}
# O serviço marca assim o pedido de confirmação. Escrito pelo agente, não vale: sai da resposta.
CODE = re.compile(r'\(\s*confirmação\s+[A-Z0-9]{6}\s*\)', re.I)
# O painel tira as entregas de arquivo da resposta. Sem elas, o que sobra também não pode formar um código.
MEDIA = re.compile(r'''MEDIA:\s*(?:"[^"\n]*"|'[^'\n]*'|[^\s<>]+)''')
ASK = 'Responda **sim** para eu fazer, ou diga o que mudar.'
MAX_FILE = 25 * 1024 * 1024


class Refused(Exception):
    """Recusa ou falha do serviço da Doers; o código nunca carrega dados."""


def _request(path, payload, timeout, limit=MAX_REQUEST):
    """Um pedido e uma resposta, em uma linha de JSON cada, por um socket local."""
    connected = False
    try:
        frame = json.dumps(payload, separators=(',', ':'), allow_nan=False, ensure_ascii=limit == MAX_REQUEST).encode() + b'\n'
        if len(frame) > limit:
            raise Refused('invalid_change' if limit == MAX_REQUEST else 'too_large')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(timeout)
            connection.connect(path)
            connected = True
            connection.sendall(frame)
            with connection.makefile('rb') as response:
                raw = response.readline(MAX_RESPONSE + 1)
        if not raw.endswith(b'\n'):
            raise Refused('no_answer')
        value = json.loads(raw)
    except OSError as error:
        # Depois de conectar, o serviço pode ter recebido o pedido e feito a sua parte.
        raise Refused('no_answer' if connected or isinstance(error, TimeoutError) else 'unavailable') from None
    except (ValueError, TypeError, RecursionError):
        raise Refused('unavailable') from None
    if isinstance(value, dict) and isinstance(value.get('error'), dict):
        raise Refused(str(value['error'].get('code')))
    if not isinstance(value, dict) or not isinstance(value.get('data'), dict):
        raise Refused('unavailable')
    return value['data']


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and value.isascii() and all(33 <= ord(c) <= 126 for c in value)


def attested(event):
    """(conversa, remetente, mensagem) quando a mensagem é um privado comprovado pelo WhatsApp; senão None."""
    source, raw = getattr(event, 'source', None), getattr(event, 'raw_message', None)
    receipt = raw.get('readReceiptKey') if isinstance(raw, dict) else None
    platform = getattr(source, 'platform', None)
    chat, sender, message = (getattr(source, 'chat_id', None), getattr(source, 'user_id', None),
                             getattr(event, 'message_id', None))
    if (getattr(platform, 'value', platform) != 'whatsapp' or getattr(source, 'chat_type', None) != 'dm'
            # O Hermes junta mensagens seguidas em uma só e guarda a comprovação apenas da primeira.
            or ECHO in (getattr(event, 'text', None) or '')
            or getattr(event, 'internal', True) or getattr(event, 'inherit_channel_pin', False)
            or getattr(source, 'is_bot', False) or getattr(source, 'profile_route_rejected', False)
            or getattr(source, 'shared_session', False) or getattr(source, 'profile', None) not in (None, '', 'default')
            or not all(map(_text, (chat, sender, message)))
            # O Baileys usa o próprio LID quando o privado não traz o telefone; o relay associa os dois.
            or not (PN.fullmatch(sender) and (chat == sender or LID.fullmatch(chat)) or chat == sender and LID.fullmatch(chat))
            or not isinstance(receipt, dict) or receipt.get('fromMe') is not False
            or raw.get('isGroup') is not False or raw.get('fromOwner') is not False or raw.get('fromMe') is True
            or (raw.get('chatId'), raw.get('senderId'), raw.get('messageId')) != (chat, sender, message)
            or (receipt.get('remoteJid'), receipt.get('id')) != (chat, message)):
        return None
    return chat, sender, message


class Panel:
    """Leva cada chamada ao serviço da Doers que responde por aquela conversa."""

    def __init__(self, catalog):
        self.catalog, self.messages, self.lock = catalog, OrderedDict(), Lock()
        # Pedidos de confirmação: os que faltam mostrar, por sessão, e os já mostrados no WhatsApp, por conversa.
        self.waiting, self.shown = OrderedDict(), {}
        # A última mensagem de cada conversa do WhatsApp, para saber se chegou outra durante o turno.
        self.latest = OrderedDict()

    def admit(self, event=None, **_):
        """Guarda a prova da mensagem na entrada, porque o Hermes recria o evento sem ela antes do turno.

        Nunca descarta nem altera a mensagem. Depois de reiniciar o gateway a prova se perde e a
        consulta é recusada até a mensagem seguinte. Uma mensagem sem prova encerra a permissão em uso
        naquela conversa, porque o Hermes pode juntar o texto dela ao turno em andamento. O voto em
        enquete não: a ponte só repassa opções que o próprio agente ofereceu.
        """
        raw = getattr(event, 'raw_message', None)
        if isinstance(raw, dict) and raw.get('mediaType') == 'poll_update' and raw.get('body') == getattr(event, 'text', None):
            return
        found, chat = attested(event), getattr(getattr(event, 'source', None), 'chat_id', None)
        with self.lock:
            # A confirmação vale só para a mensagem logo depois da resposta que a mostrou.
            shown = self.shown.pop(chat, ())
            self.latest.pop(chat, None)
            self.latest[chat] = getattr(event, 'message_id', None), (getattr(event, 'text', None) or '').strip()
            while len(self.latest) > MAX_MESSAGES:
                self.latest.popitem(last=False)
            if found:
                self.messages[found] = shown
                while len(self.messages) > MAX_MESSAGES:
                    self.messages.popitem(last=False)
            else:
                for known in [k for k in self.messages if k[0] == chat]:
                    del self.messages[known]

    def turn_message(self):
        """O privado comprovado do turno em execução, ou None.

        A mensagem vem do evento que o Hermes liga ao turno. O número guardado na sessão não serve:
        quando uma mensagem interrompe a outra, ele continua sendo o da primeira.
        """
        from agent.delegation_context import is_delegated_child_context
        from gateway.session_context import _SESSION_TURN_EVENT, get_session_env
        event = _SESSION_TURN_EVENT.get()
        source = getattr(event, 'source', None)
        found = getattr(source, 'chat_id', None), getattr(source, 'user_id', None), getattr(event, 'message_id', None)
        with self.lock:
            known = found in self.messages
        if (not known or getattr(event, 'internal', True) or is_delegated_child_context()
                or get_session_env('HERMES_SESSION_PROFILE', '') not in ('', 'default')
                or any(get_session_env(name, '') != value for name, value in (
                    ('HERMES_SESSION_PLATFORM', 'whatsapp'), ('HERMES_SESSION_CHAT_ID', found[0]),
                    ('HERMES_SESSION_USER_ID', found[1]), ('HERMES_SESSION_ACTOR_ID', found[1])))):
            return None
        return found

    def _still_latest(self):
        """Nenhuma mensagem chegou depois das que este turno responde. As que o Hermes juntou fazem parte do texto dele."""
        from gateway.session_context import _SESSION_TURN_EVENT
        found = self.turn_message()
        message, text = self.latest.get(found[0], (None, '')) if found else (None, '')
        whole = (getattr(_SESSION_TURN_EVENT.get(), 'text', None) or '').strip()
        return message is not None and (message == found[2] or bool(text) and whole.endswith('\n' + text))

    def end_turn(self, session_id=None, **_):
        """Fim do turno: a mensagem deixa de autorizar, também para o que ficou em segundo plano."""
        from gateway.session_context import get_session_env
        found = self.turn_message()
        if found and session_id == get_session_env('HERMES_SESSION_ID', ''):
            with self.lock:
                self.messages.pop(found, None)

    @staticmethod
    def _panel_turn(session_id, task_id):
        """A identidade da conversa do painel, dada pelo Hermes."""
        from gateway.session_context import get_session_env
        session = next((s for s in (session_id, task_id) if isinstance(s, str) and OFFICE_SESSION.fullmatch(s)), None)
        if session is None or get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server':
            raise Refused('unavailable')
        return dict(organization_id=None, agent_id=None, session_id=session,
                    profile_id=get_session_env('HERMES_SESSION_PROFILE', '') or 'default')

    def apps(self, args, *, session_id=None, task_id=None, **_):
        args = args if isinstance(args, dict) else {}
        try:
            action, fields = args.get('acao') or None, args.get('parametros') or {}
            if not isinstance(action, (str, type(None))) or not isinstance(fields, dict):
                raise Refused('invalid_change')
            send = self._apps_channel(session_id, task_id)
            result = self._attach(send, fields) if action == 'anexar' else send(action, fields)
            asked, gone = result.pop('confirmar', None), result.pop('retirar', None)
            if isinstance(asked, list):
                self._wait(asked, {session_id, task_id} - {None}, gone if isinstance(gone, list) else ())
        except Refused as error:
            result = {'erro': APPS_ERRORS.get(str(error), APPS_UNAVAILABLE)}
        return json.dumps(result, ensure_ascii=False)

    def _apps_channel(self, session_id, task_id):
        """Função que leva uma ação ao serviço desta conversa, ou recusa."""
        from agent.delegation_context import is_delegated_child_context
        from gateway.session_context import _SESSION_TURN_EVENT, get_session_env
        platform = get_session_env('HERMES_SESSION_PLATFORM', '') or ''
        if is_delegated_child_context():  # A pessoa pediu ao agente dela, não a um ajudante.
            raise Refused('unavailable')
        if platform == 'api_server' and (path := os.environ.get(PANEL_SOCKET)):
            base = dict(self._panel_turn(session_id, task_id), operation='connected_action')
            return lambda action, arguments: _request(path, dict(base, action=action, arguments=arguments), 58, MAX_WORKSPACE_REQUEST)
        if platform == 'whatsapp' and (path := os.environ.get(WHATSAPP_SOCKET)):
            found, session = self.turn_message(), get_session_env('HERMES_SESSION_ID', '')
            if found is None or not _text(session) or session_id not in (None, session):
                raise Refused('unavailable')
            # O texto do turno, com todas as mensagens que o Hermes juntou: "sim" seguido de "espera" não é um sim.
            text = (getattr(_SESSION_TURN_EVENT.get(), 'text', None) or '')[:1000]
            with self.lock:
                shown = self.messages.get(found, ())
            message = dict(zip(('chat', 'sender', 'message'), found), profile='default', session=session)

            def send(action, arguments):
                result = _request(path, dict(operation='connected_action', message=message, action=action, arguments=arguments,
                                             text=text, shown=list(shown)), 58, MAX_WORKSPACE_REQUEST)
                if self.turn_message() != found:  # O turno terminou enquanto a ação corria.
                    raise Refused('no_answer')
                return result
            return send
        raise Refused('unavailable')

    @staticmethod
    def _attach(send, fields):
        """Leva um arquivo do agente direto ao depósito do serviço de integrações. Quem decide se ele pode sair é o Hermes."""
        from gateway.platforms.base import validate_media_delivery_path
        path = validate_media_delivery_path(fields.get('caminho')) if isinstance(fields.get('caminho'), str) else None
        try:
            if not path or not 0 < os.path.getsize(path) <= MAX_FILE:
                raise Refused('file')
            data = Path(path).read_bytes()
        except OSError:
            raise Refused('file') from None
        kind = mimetypes.guess_type(path)[0] or 'application/octet-stream'
        result = send('anexar', {'ferramenta': fields.get('ferramenta'), 'nome': Path(path).name, 'tipo': kind,
                                 'md5': hashlib.md5(data, usedforsecurity=False).hexdigest()})
        target = result.pop('envio', None)
        if not isinstance(target, dict):
            return result
        address = target.get('endereco')
        if not isinstance(address, str) or not address.startswith('https://'):
            raise Refused('upload')
        headers = {'Content-Type': kind} | ({'x-ms-blob-type': 'BlockBlob'} if target.get('azure') else {})
        try:
            with urllib.request.urlopen(urllib.request.Request(address, data=data, headers=headers, method='PUT'), timeout=50) as answer:
                if answer.status not in (200, 201):
                    raise Refused('upload')
        except (OSError, ValueError):
            raise Refused('upload') from None
        return result | {'aviso': 'Use o valor de "arquivo" no parâmetro de arquivo da ação.'}

    def _wait(self, asked, sessions, gone=()):
        """Guarda o que a pessoa precisa ler antes do sim, até a resposta deste turno. O que deixou de valer sai."""
        rows = {row['codigo']: row['texto'] for row in asked if isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ('codigo', 'texto'))}
        with self.lock:
            entry = next((self.waiting[s] for s in sessions if s in self.waiting), {})
            for code in [known for known in entry if known in gone]:
                del entry[code]
            entry.update(rows)
            for session in sessions:
                self.waiting[session] = entry
            while len(self.waiting) > MAX_MESSAGES:
                self.waiting.popitem(last=False)

    def finish(self, response_text=None, session_id=None, platform=None, **_):
        """Fim da resposta: tira qualquer código escrito pelo agente e acrescenta os pedidos verdadeiros."""
        from agent.delegation_context import is_delegated_child_context
        from gateway.session_context import get_session_env
        if not isinstance(response_text, str) or is_delegated_child_context():
            return None
        latest = get_session_env('HERMES_SESSION_PLATFORM', '') == 'whatsapp' and self._still_latest()
        with self.lock:
            entry = self.waiting.pop(session_id, None)
            for session in [s for s, known in self.waiting.items() if known is entry]:
                del self.waiting[session]
            # Com outra mensagem já na fila, o próximo "sim" pode ser sobre ela: o serviço pergunta de novo.
            if entry and latest:
                self.shown[get_session_env('HERMES_SESSION_CHAT_ID', '')] = tuple(entry)
        text, previous = response_text, None
        while text != previous:  # Tirar um código de dentro de outro pode formar um terceiro.
            text, previous = CODE.sub('', text), text
        while CODE.search(bare := MEDIA.sub('', text)):
            text = CODE.sub('', bare)
        if entry:
            text = '\n\n'.join([text.rstrip(), *entry.values(), ASK])
        return text if text != response_text else None

    def workspace(self, args, *, session_id=None, task_id=None, **_):
        args = args if isinstance(args, dict) else {}
        try:
            if not (path := os.environ.get(PANEL_SOCKET)):
                raise Refused('unavailable')
            result = _request(path, dict(self._panel_turn(session_id, task_id), operation='workspace_tool', action=args.get('acao') or None,
                                         arguments=args.get('parametros') or {}), 30, MAX_WORKSPACE_REQUEST)
        except Refused as error:
            result = {'erro': WORKSPACE_ERRORS.get(str(error), WORKSPACE_UNAVAILABLE)}
        return json.dumps(result, ensure_ascii=False)

    def _channel(self, session_id, task_id):
        """Função que fala com o serviço desta conversa, ou recusa."""
        from gateway.session_context import get_session_env
        env = lambda name: get_session_env(name, '') or ''  # noqa: E731
        platform = env('HERMES_SESSION_PLATFORM')
        if platform == 'api_server' and (path := os.environ.get(PANEL_SOCKET)):
            base = self._panel_turn(session_id, task_id)
            return lambda execute, **fields: _request(path, dict(
                base, operation='integration_read_execute' if execute else 'integration_read_tools', **fields), 14 if execute else 3)
        if platform == 'whatsapp' and (path := os.environ.get(WHATSAPP_SOCKET)):
            found, session = self.turn_message(), env('HERMES_SESSION_ID')
            if found is None or not _text(session) or session_id not in (None, session):
                raise Refused('unavailable')
            message = dict(zip(('chat', 'sender', 'message'), found), profile='default', session=session)

            def send(execute, **fields):
                result = _request(path, dict(operation='integration_action_read' if execute else 'integration_action_tools',
                                             message=message, **fields), 16 if execute else 7)
                if self.turn_message() != found:  # O turno terminou enquanto a consulta corria.
                    raise Refused('unavailable')
                return result
            return send
        raise Refused('unavailable')

    def handle(self, args, *, session_id=None, task_id=None, **_):
        try:
            args = args if isinstance(args, dict) else {}
            name, arguments = args.get('consulta'), args.get('parametros')
            send = self._channel(session_id, task_id)
            if name:
                if not isinstance(name, str) or name not in self.catalog:
                    raise Refused('unavailable')
                if not isinstance(arguments, (dict, type(None))):
                    raise Refused('invalid_change')
                result = send(True, tool_name=name, arguments=arguments or {})
            else:
                names = send(False).get('tools')
                names = [n for n in names if isinstance(n, str) and n in self.catalog] if isinstance(names, list) else []
                result = {'consultas': [dict(self.catalog[n], consulta=n) for n in dict.fromkeys(names)]}
                if not names:
                    result['aviso'] = 'Nenhuma conta conectada está liberada nesta conversa. Conecte em Integrações, no painel.'
        except Refused as error:
            result = {'error': ERRORS.get(str(error), UNAVAILABLE)}
        return json.dumps(result, ensure_ascii=False)


def panel_available():
    return bool(os.environ.get(PANEL_SOCKET))


def available():
    return bool(os.environ.get(PANEL_SOCKET) or os.environ.get(WHATSAPP_SOCKET))


def register(ctx):
    panel = Panel(json.loads(Path(__file__).with_name('catalogo.json').read_text(encoding='utf-8')))
    # A partir da 1.0 o Hermes permite limitar a ferramenta aos canais em que ela funciona.
    scoped = {'default_platforms': PLATFORMS} if 'default_platforms' in inspect.signature(ctx.register_tool).parameters else {}
    ctx.register_tool(name=NAME, toolset=TOOLSET, schema=SCHEMA, handler=panel.handle, check_fn=available, **scoped)
    ctx.register_tool(name=APPS, toolset=TOOLSET, schema=APPS_SCHEMA, handler=panel.apps, check_fn=available, **scoped)
    ctx.register_tool(name=WORKSPACE, toolset=TOOLSET, schema=WORKSPACE_SCHEMA, handler=panel.workspace, check_fn=panel_available, **scoped)
    ctx.register_hook('pre_gateway_dispatch', panel.admit)
    ctx.register_hook('transform_llm_output', panel.finish)
    ctx.register_hook('on_session_end', panel.end_turn)
