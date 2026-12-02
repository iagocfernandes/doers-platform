"""Keep ClickUp work in the connector before opening a browser in a private turn."""

from contextvars import ContextVar
from dataclasses import dataclass
import json
import re


CLICKUP_TURN = ContextVar('doers_whatsapp_clickup_turn', default=None)
_CLICKUP_REFERENCE = re.compile(
    r'\b(?:click\s*up|agenda\s+(?:do\s+)?gustavo|tarefas?\s+pessoa(?:l|is)|'
    r'gest[aã]o\s+pessoal|crm\s+comercial|resumo\s+do\s+dia|o que (?:eu )?tenho (?:para )?hoje)\b', re.I,
)
_PERSONAL_WORK = re.compile(r'\b(?:agenda|compromissos?|reuni(?:[aã]o|[oõ]es)|tarefas?|cards?)\b', re.I)
_OTHER_WORKSPACE = re.compile(
    r'\b(?:google\s+agenda|google\s+calendar|notion|jira|trello|asana|linear|todoist|monday|'
    r'slack|outlook|google\s+(?:meet|drive|sheets|planilhas))\b', re.I,
)
_CLICKUP_VIEWS = re.compile(
    r'\b(?:caixa\s+de\s+entrada|inbox|favoritos)\s+(?:d[eo]|n[o])\s+(?:o\s+)?click\s*up\b', re.I,
)
_SCREENSHOT = re.compile(
    r'\b(?:tire|capture|mostre|mande|envie)\s+(?:(?:um|uma|o|a|me)\s+){0,2}'
    r'(?:captura\s+de\s+tela|screenshot|print)\b', re.I,
)
_EXPLICIT_BROWSER = re.compile(
    r'^\s*(?:steve[, ]+)?(?:por favor[, ]+)?(?:(?:use|usa)\s+(?:o\s+)?navegador|'
    r'(?:abra|abre|acesse|acessa)\b[^.!?\n]{0,100}\b(?:no|pelo|via)\s+(?:o\s+)?navegador)\b', re.I,
)
_OPTIONAL_BROWSER = re.compile(
    r'\b(?:se (?:for )?(?:precisar|necess[aá]rio)|se (?:a integra[cç][aã]o )?n[aã]o (?:der|funcionar)|s[oó] se)\b',
    re.I,
)
_WRITE = re.compile(
    r'\b(?:crie|cria|criar|agende|agendar|reagende|marque|marcar|registre|registrar|anote|anotar|'
    r'adicione|adicionar|acrescente|acrescentar|coloque|colocar|mude|mudar|edite|editar|'
    r'altere|alterar|atualize|atualizar|conclua|concluir|remova|exclua|apague)\b', re.I,
)
_FULL_READ = re.compile(r'\b(?:todos?|todas?|complet[ao]s?|inteir[ao]s?|sem cortes)\b', re.I)
_AGENDA_PAIR = re.compile(r'\b(?:dois|2)\s+(?:compromissos|agendamentos)\b', re.I)
_AGENDA_DESTINATION = re.compile(r'\b(?:agenda\s+(?:do\s+)?gustavo|na\s+(?:minha\s+)?agenda)\b', re.I)
_AGENDA_CREATE = re.compile(
    r'^\s*(?:\[[^\n\]]{1,70}\]\s*)?(?:steve[\s,:]+)?(?:por favor[\s,]+)?'
    r'(?:crie|cria|agende|agenda|registre|registra|marca|marque|coloca|coloque|pode (?:criar|agendar|marcar))\b', re.I,
)
_AGENDA_DETAILS = re.compile(r'\b(?:at[eé]|dura[cç][aã]o|durante|convid\w*|status|lembret\w*|meet|zoom|descri[cç][aã]o|prioridade)\b', re.I)
_URL_HOST = re.compile(r'https?://([a-z0-9.-]+)(?=[:/?#\s"\x27\\)]|$)', re.I)
_READ_ERRORS = frozenset(('integration_authorization_required', 'integration_not_connected',
                          'integration_upstream_unavailable', 'integration_response_invalid'))


_GUIDANCE = (
    'Para agenda, tarefas, CRM e descrições de cards no ClickUp, use primeiro as ferramentas da integração '
    'direta do ClickUp disponíveis neste turno. Uma leitura completa ou gravação confirmada encerra essa '
    'etapa. Abra o navegador para operações que dependem da interface, como a caixa de entrada do ClickUp, '
    'ou para completar uma leitura que a integração não conseguiu fazer. Se uma gravação não foi confirmada, '
    'consulte o estado antes de repetir.'
)


def is_clickup_request(text):
    return bool(
        _CLICKUP_REFERENCE.search(text)
        or _PERSONAL_WORK.search(text) and not _OTHER_WORKSPACE.search(text)
    )


def is_simple_agenda_pair(text):
    return bool(_AGENDA_CREATE.match(text) and _AGENDA_PAIR.search(text) and _AGENDA_DESTINATION.search(text)
                and not _OTHER_WORKSPACE.search(text) and not _AGENDA_DETAILS.search(text))


@dataclass
class ClickUpTurn:
    message: str = ''
    connected: bool | None = None
    read_incomplete: bool = False
    used_clickup: bool = False
    tried_write: bool = False
    uncertain_write: bool = False
    agenda_pair: bool = False

    def record(self, name, result, writing):
        if not name.startswith('clickup_'):
            return
        self.used_clickup = True
        if writing:
            if (not result or result.get('code') in ('clickup_write_unconfirmed', 'idempotency_conflict')
                    or any(item.get('state') == 'unconfirmed' for item in result.get('appointments', ()))):
                self.uncertain_write = True
            return
        self.read_incomplete = bool(
            not result or result.get('code') in _READ_ERRORS
            or result.get('truncated') and (name == 'clickup_read_task' or _FULL_READ.search(self.message))
            or name == 'clickup_read_task' and isinstance(result.get('task'), dict)
            and all(result['task'].get(field) is None for field in ('description', 'markdown_description'))
        )


def integration_guidance():
    turn = CLICKUP_TURN.get()
    if turn and turn.agenda_pair:
        return ('Para o pedido atual de dois compromissos, use diretamente '
                'doers_native_whatsapp_clickup_create_agenda_pair com os dois horários. '
                'Esse destino já é a Agenda Gustavo. Dispense descoberta de lista, navegador e leituras preliminares. '
                'Quando houver os dois recibos, responda com os horários e links. '
                'Se faltar título, data ou hora, pergunte somente o dado que falta.')
    return _GUIDANCE if turn and (turn.connected or is_clickup_request(turn.message)) else ''


def browser_block(arguments):
    """Return a tool error before the browser handler can start Chromium."""
    turn = CLICKUP_TURN.get()
    if turn is None:
        return None
    hosts = {host.lower().rstrip('.') for host in _URL_HOST.findall(json.dumps(arguments, ensure_ascii=False))}
    targets_clickup = any(host in ('app.clickup.com', 'api.clickup.com') or host.endswith('.app.clickup.com')
                          for host in hosts)
    if hosts and not targets_clickup:
        return None
    if not (targets_clickup or turn.used_clickup or is_clickup_request(turn.message)):
        return None
    if turn.uncertain_write:
        return 'O ClickUp ainda não confirmou a gravação. Confira o estado pela integração antes de repetir.'
    explicit_browser = _EXPLICIT_BROWSER.search(turn.message) and not _OPTIONAL_BROWSER.search(turn.message)
    if _CLICKUP_VIEWS.search(turn.message) or _SCREENSHOT.search(turn.message) or explicit_browser:
        return None
    if (turn.connected is False or turn.read_incomplete) and not (turn.tried_write or _WRITE.search(turn.message)):
        return None
    return 'Use primeiro a integração direta do ClickUp. Abra o navegador apenas se a operação depender da interface ou se a leitura ficar incompleta.'
