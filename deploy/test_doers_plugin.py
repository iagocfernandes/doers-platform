"""Regras do plugin da Doers sem o Hermes. A prova com o gateway real fica em scripts/native-doers-plugin-smoke.py."""
import importlib.util
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from backend.member_access import REVOKED, UNAVAILABLE as ACCESS_UNAVAILABLE
from backend.office_connected_tools import descriptors

FOLDER = Path(__file__).resolve().parents[1] / 'deploy/hermes_plugin/doers-painel'
spec = importlib.util.spec_from_file_location('doers_painel_plugin', FOLDER / '__init__.py')
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

PHONE, LID, MAIL = '15550102030@s.whatsapp.net', '12345678901@lid', 'gmail_search_messages'
CATALOG = json.loads((FOLDER / 'catalogo.json').read_text(encoding='utf-8'))
OFFICE = 'office_' + 'a' * 64


def message(identifier='ABC', chat=LID, sender=PHONE, source=(), raw=(), **event):
    route = dict(platform='whatsapp', chat_type='dm', chat_id=chat, user_id=sender, profile='') | dict(source)
    witness = dict(chatId=chat, senderId=sender, messageId=identifier, isGroup=False, fromOwner=False,
                   readReceiptKey=dict(remoteJid=chat, id=identifier, fromMe=False)) | dict(raw)
    return SimpleNamespace(**dict(message_id=identifier, internal=False, raw_message=witness, source=SimpleNamespace(**route)) | event)


class DoersPluginTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(dir='/tmp')
        self.addCleanup(directory.cleanup)
        self.path, self.asked, self.answer = directory.name + '/s', [], {'data': {'tools': [MAIL, 'desconhecida', 7]}}
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(self.path)
        listener.listen()
        self.addCleanup(listener.close)

        def serve():
            while True:
                try:
                    stream, _ = listener.accept()
                except OSError:
                    return
                with stream, stream.makefile('rb') as lines:
                    if not (line := lines.readline()):
                        continue
                    self.asked.append(json.loads(line))
                    stream.sendall(self.answer if isinstance(self.answer, bytes) else json.dumps(self.answer).encode() + b'\n')
        Thread(target=serve, daemon=True).start()
        self.session, self.event, self.child = {}, None, False
        context, delegation = ModuleType('gateway.session_context'), ModuleType('agent.delegation_context')
        context.get_session_env = lambda name, default='': self.session.get(name, default)
        context._SESSION_TURN_EVENT = SimpleNamespace(get=lambda: self.event)
        delegation.is_delegated_child_context = lambda: self.child
        for patcher in (patch.dict('sys.modules', {'gateway': ModuleType('gateway'), 'agent': ModuleType('agent'),
                                                   'gateway.session_context': context, 'agent.delegation_context': delegation}),
                        patch.dict('os.environ', {plugin.PANEL_SOCKET: self.path, plugin.WHATSAPP_SOCKET: self.path})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.panel = plugin.Panel(CATALOG)

    def call(self, session, **args):
        return json.loads(self.panel.handle(args, session_id=session))

    def whatsapp(self, event, admit=None):
        """O Hermes entrega o evento na entrada e o recria, sem a prova, no turno."""
        self.panel.admit(admit or event)
        self.event = SimpleNamespace(**vars(event) | {'raw_message': None})
        self.session = dict(HERMES_SESSION_PLATFORM='whatsapp', HERMES_SESSION_ID='sessao', HERMES_SESSION_CHAT_ID=event.source.chat_id,
                            HERMES_SESSION_USER_ID=event.source.user_id, HERMES_SESSION_ACTOR_ID=event.source.user_id)

    def assertRefused(self, session='sessao', **args):
        before = len(self.asked)
        self.assertEqual(self.call(session, **args or {'consulta': MAIL}), {'error': plugin.UNAVAILABLE})
        self.assertEqual(len(self.asked), before, 'um pedido recusado saiu do plugin')

    def test_catalog_and_messages_follow_the_panel(self):
        self.assertEqual(CATALOG, {name: {'descricao': description, 'parametros': parameters}
                                   for name, (_, _, description, parameters) in descriptors().items()},
                         'Gere de novo: python scripts/build-doers-plugin-catalog.py')
        self.assertLessEqual({REVOKED, ACCESS_UNAVAILABLE}, plugin.ERRORS.keys())

    def test_panel_conversation_lists_and_reads_with_the_native_identity(self):
        self.session = {'HERMES_SESSION_PLATFORM': 'api_server', 'HERMES_SESSION_PROFILE': 'agent-1'}
        self.assertEqual([c['consulta'] for c in self.call(OFFICE)['consultas']], [MAIL])
        self.answer = {'data': {'mensagens': []}}
        # O modelo não escolhe pessoa, organização nem perfil: parâmetros extras não chegam ao serviço.
        self.assertEqual(self.call(OFFICE, consulta=MAIL, parametros={'q': 'x'}, profile_id='default'), {'mensagens': []})
        self.assertEqual(self.asked[1], dict(operation='integration_read_execute', organization_id=None, agent_id=None,
                                             session_id=OFFICE, profile_id='agent-1', tool_name=MAIL, arguments={'q': 'x'}))

    def test_other_places_sessions_and_unknown_queries_never_reach_the_service(self):
        self.session = {'HERMES_SESSION_PLATFORM': 'api_server'}
        for session in (None, '', 'office_curta', 'outra'):
            self.assertRefused(session)
        for unknown in ('apagar_tudo', [MAIL], {'a': 1}, 7):
            self.assertRefused(OFFICE, consulta=unknown)
        for platform in ('', 'cli', 'slack', 'telegram', 'cron'):
            self.session = {'HERMES_SESSION_PLATFORM': platform}
            self.assertRefused(OFFICE)

    def test_the_workspace_goes_to_the_panel_with_the_native_identity(self):
        self.session = {'HERMES_SESSION_PLATFORM': 'api_server', 'HERMES_SESSION_PROFILE': 'agent-1'}
        ask = lambda session=OFFICE, **args: json.loads(self.panel.workspace(args, session_id=session, task_id=None))  # noqa: E731
        self.answer = {'data': {'criado': 'Guia'}}
        page = {'titulo': 'Guia', 'texto': 'ação ' * 3200}
        self.assertEqual(ask(acao='criar_pagina', parametros=page, profile_id='default'), {'criado': 'Guia'})
        ask()
        base = dict(operation='workspace_tool', organization_id=None, agent_id=None, session_id=OFFICE, profile_id='agent-1')
        self.assertEqual(self.asked, [base | dict(action='criar_pagina', arguments=page), base | dict(action=None, arguments={})])
        # Uma ação que este plugin não conhece também segue: quem responde é o serviço.
        ask(acao='acao_futura')
        self.assertEqual(self.asked[-1]['action'], 'acao_futura')
        self.assertIn('grande demais', ask(acao='criar_pagina', parametros={'texto': 'x' * 400000})['erro'])
        self.answer = {'error': {'code': 'interno-secreto'}}
        self.assertEqual(ask(), {'erro': plugin.WORKSPACE_UNAVAILABLE})
        self.answer = {'error': {'code': 'broker_unavailable'}}
        self.assertEqual(ask(), {'erro': plugin.AGAIN})
        self.answer = b''  # O painel reiniciou no meio do pedido.
        self.assertEqual(ask(), {'erro': plugin.AGAIN})
        for step, error, said in (('connect', TimeoutError, plugin.AGAIN), ('sendall', BrokenPipeError, plugin.AGAIN),
                                  ('connect', ConnectionRefusedError, plugin.WORKSPACE_UNAVAILABLE)):
            with self.subTest(step=step, error=error), patch.object(plugin.socket.socket, step, side_effect=error):
                self.assertEqual(ask(), {'erro': said})
        known = len(self.asked)
        self.assertEqual(ask('outra'), {'erro': plugin.WORKSPACE_UNAVAILABLE})
        self.session = {'HERMES_SESSION_PLATFORM': 'whatsapp'}
        self.assertEqual(ask(), {'erro': plugin.WORKSPACE_UNAVAILABLE})
        self.assertEqual(len(self.asked), known)

    def test_service_errors_are_translated_without_details(self):
        self.session = {'HERMES_SESSION_PLATFORM': 'api_server'}
        for answer, expected in (({'error': {'code': REVOKED, 'status': 403}}, plugin.ERRORS[REVOKED]),
                                 ({'error': {'code': 'interno-secreto'}}, plugin.UNAVAILABLE), ({'data': []}, plugin.UNAVAILABLE),
                                 (b'lixo\n', plugin.UNAVAILABLE), (b'{"data":{}}', plugin.UNAVAILABLE), ({}, plugin.UNAVAILABLE)):
            self.answer = answer
            self.assertEqual(self.call(OFFICE, consulta=MAIL), {'error': expected})
        self.assertEqual(self.call(OFFICE, consulta=MAIL, parametros=[1]), {'error': plugin.ERRORS['invalid_change']})
        self.assertEqual(self.call(OFFICE, consulta=MAIL, parametros={'q': 'x' * 20000}), {'error': plugin.ERRORS['invalid_change']})

    def test_whatsapp_uses_only_the_proven_private_message_of_the_running_turn(self):
        for chat, sender in ((LID, PHONE), (PHONE, PHONE), (LID, LID)):
            self.whatsapp(message(chat=chat, sender=sender))
            self.assertIn('consultas', self.call('sessao'))
            self.assertEqual(self.asked[-1], {'operation': 'integration_action_tools', 'message': dict(
                chat=chat, sender=sender, message='ABC', profile='default', session='sessao')})
        for changes in (dict(source={'chat_type': 'group'}), dict(source={'platform': 'telegram'}), dict(source={'is_bot': True}),
                        dict(source={'shared_session': True}), dict(source={'profile': 'outro'}), dict(internal=True),
                        dict(raw_message=None), dict(raw={'isGroup': True}), dict(raw={'fromOwner': True}), dict(raw={'fromMe': True}),
                        dict(raw={'senderId': '15550109999@s.whatsapp.net'}), dict(raw={'messageId': 'OUTRA'}),
                        dict(raw={'readReceiptKey': None}), dict(raw={'readReceiptKey': dict(remoteJid=LID, id='ABC', fromMe=True)}),
                        dict(sender='nome'), dict(chat='120363000000000001@g.us')):
            with self.subTest(changes=changes):
                self.panel = plugin.Panel(CATALOG)
                self.whatsapp(message(**changes))
                self.assertRefused()

    def test_whatsapp_refuses_subagents_other_profiles_and_borrowed_identity(self):
        self.whatsapp(message())
        self.child = True
        self.assertRefused()
        self.child = False
        for name, value in (('HERMES_SESSION_PROFILE', 'agent-1'), ('HERMES_SESSION_ACTOR_ID', 'outro'),
                            ('HERMES_SESSION_CHAT_ID', PHONE), ('HERMES_SESSION_USER_ID', 'outro')):
            with patch.dict(self.session, {name: value}):
                self.assertRefused()
        self.assertRefused('outra-sessao')
        # O turno passou a ser de um aviso interno, com a sessão ainda apontando para a mensagem da pessoa.
        for event in (None, message('AVISO'), message(internal=True)):
            current, self.event = self.event, event
            self.assertRefused()
            self.event = current
        self.assertIn('consultas', self.call('sessao'))

    def test_whatsapp_permission_ends_with_the_turn_or_an_unproven_message(self):
        self.whatsapp(message())
        self.panel.end_turn(session_id='outra')
        self.assertIn('consultas', self.call('sessao'))
        self.panel.end_turn(session_id='sessao')
        self.assertRefused()
        self.whatsapp(message('DEF'))
        self.panel.admit(message('GHI', chat=PHONE))
        self.assertIn('consultas', self.call('sessao'))
        # O voto na enquete do agente responde ao turno; juntado a outro texto, encerra a permissão.
        vote = dict(mediaType='poll_update', body='Gmail', readReceiptKey=None)
        self.panel.admit(message('VOTO', raw=vote, text='Gmail'))
        self.assertIn('consultas', self.call('sessao'))
        self.panel.admit(message('VOTO', raw=vote, text='Gmail\n[owner reply] outro pedido'))
        self.assertRefused()
        self.whatsapp(message('JKL', text='oi'))
        self.assertIn('consultas', self.call('sessao'))
        self.panel.admit(message('ECO', raw={'fromOwner': True}))
        self.assertRefused()
        # Mensagens juntadas pelo Hermes: a comprovação é da primeira, mas o texto traz o eco.
        self.whatsapp(message('MNO', text='oi\n[owner reply] outro pedido'))
        self.assertRefused()

    def test_registration_uses_only_the_native_surface(self):
        class Context:
            def __init__(self):
                self.tools, self.hooks = [], []

            def register_tool(self, **kwargs):
                self.tools.append(kwargs)

            def register_hook(self, name, _callback):
                self.hooks.append(name)

        class ScopedContext(Context):
            def register_tool(self, default_platforms=(), **kwargs):
                super().register_tool(default_platforms=default_platforms, **kwargs)
        for context, scoped in ((Context(), None), (ScopedContext(), plugin.PLATFORMS)):
            plugin.register(context)
            self.assertEqual([(t['name'], t['toolset'], t.get('default_platforms')) for t in context.tools],
                             [(plugin.NAME, plugin.TOOLSET, scoped), (plugin.WORKSPACE, plugin.TOOLSET, scoped)])
            self.assertEqual(context.hooks, ['pre_gateway_dispatch', 'on_session_end'])
        self.assertTrue(plugin.available())
        with patch.dict('os.environ', clear=True):
            self.assertFalse(plugin.available() or plugin.panel_available())


if __name__ == '__main__':
    unittest.main()
