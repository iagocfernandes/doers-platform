"""Google capabilities shared by the hosted connector and private WhatsApp."""
import re

from backend.google_calendar_write import ACTIONS as CALENDAR_WRITES, READ_ACTIONS as CALENDAR_READS
from backend.google_sheets_write import ACTIONS as SHEETS_WRITES, READ_ACTIONS as SHEETS_READS
from backend.gmail_send import ACTIONS as GMAIL_WRITES

READ_ACTIONS = {**CALENDAR_READS, **SHEETS_READS}
WRITE_ACTIONS = {**CALENDAR_WRITES, **SHEETS_WRITES, **GMAIL_WRITES}
GOOGLE_AUTH = 'https://www.googleapis.com/auth/'
WRITE_SCOPES = {
    'gmail': frozenset(('https://mail.google.com/', 'gmail.modify', 'gmail.send', 'gmail.compose')),
    'googlecalendar': frozenset(('calendar', 'calendar.events', 'calendar.events.owned')),
    'googlesheets': frozenset(('spreadsheets', 'drive', 'drive.file')),
}

_REQUEST = re.compile(
    r'^(?:(?:oi +)?steve[, ]+)?(?:por favor[, ]+)?(?:me +)?'
    r'(?:(?:você +)?(?:consegue|pode|poderia|tente|quero|preciso) +(?:me +|que +(?:você +)?)?)?'
    r'(?P<verb>crie|cria|criar|agende|agenda|agendar|marque|marcar|adicione|adicionar|'
    r'atualize|atualizar|edite|editar|insira|inserir|preencha|preencher|'
    r'registre|registrar|acrescente|acrescentar|altere|alterar|monte|montar|corrija|corrigir|coloque|colocar|'
    r'envie|enviar|envia|mande|mandar|manda|dispare|disparar)\b',
    re.IGNORECASE,
)
_SHEETS = re.compile(r'\b(?:planilhas?|sheets|abas?|c[eé]lulas?)\b', re.IGNORECASE)
_CALENDAR = re.compile(r'\b(?:agenda|calendar|eventos?|reuni(?:ão|ões)|meet|videochamadas?|calls?|compromissos?)\b', re.IGNORECASE)
_CANCEL = re.compile(r'\b(?:sem (?:criar|alterar|editar)|n[aã]o (?:crie|criar|edite|alterar|altere|salve))\b', re.IGNORECASE)
_GMAIL = re.compile(r'\b(?:gmail|e-?mails?)\b', re.IGNORECASE)
_GMAIL_SEND = frozenset(('envie', 'enviar', 'envia', 'mande', 'mandar', 'manda', 'dispare', 'disparar'))
_GMAIL_DESTINATION = re.compile(
    r'^\s*(?:(?:um|o|os)\s+)?(?:novo\s+)?e-?mails?\b|\b(?:por|pelo|via)\s+(?:e-?mail|gmail)\b', re.IGNORECASE,
)
_GMAIL_CANCEL = re.compile(r'\b(?:sem|n[aã]o)\s+(?:enviar?|envie|mandar?|mande|disparar?|dispare)\b', re.IGNORECASE)


def requested_toolkit(message):
    command = _REQUEST.match(message)
    if not command or _CANCEL.search(message):
        return None
    target = message[command.end():]
    if command['verb'].casefold() in _GMAIL_SEND:
        return 'gmail' if _GMAIL_DESTINATION.search(target) and not _GMAIL_CANCEL.search(target) else None
    sheets = _SHEETS.search(target)
    calendar = _CALENDAR.search(target)
    can_create_event = (command['verb'].casefold() in (
        'crie', 'cria', 'criar', 'agende', 'agenda', 'agendar', 'marque', 'marcar',
    ) or re.match(r' *(?:um |novo )?evento\b', target, re.IGNORECASE))
    if calendar and can_create_event and (not sheets or calendar.start() < sheets.start()):
        return 'googlecalendar'
    return 'googlesheets' if sheets else None


def provider_hint(message):
    if _GMAIL.search(message):
        return 'gmail'
    if _SHEETS.search(message):
        return 'googlesheets'
    if _CALENDAR.search(message):
        return 'googlecalendar'
    return None


def google_scopes(account):
    state = account.get('state')
    if not isinstance(state, dict) or state.get('authScheme') != 'OAUTH2':
        return set()
    value = state.get('val')
    scope = value.get('scope') if isinstance(value, dict) else None
    if not isinstance(scope, str) or not 0 < len(scope) <= 4096:
        return set()
    return {entry.removeprefix(GOOGLE_AUTH) for entry in re.split(r'[ ,]+', scope)
            if entry.startswith(GOOGLE_AUTH) or entry == 'https://mail.google.com/'}


def permits_write(toolkit, account):
    scopes = google_scopes(account)
    if toolkit == 'gmail' and not scopes & {'https://mail.google.com/', 'gmail.modify', 'gmail.readonly', 'gmail.metadata'}:
        return False  # The send action also resolves the authenticated mailbox profile.
    return bool(scopes & WRITE_SCOPES.get(toolkit, ()))


def permits_sheet_discovery(account):
    return bool(google_scopes(account) & {
        'drive', 'drive.file', 'drive.readonly', 'drive.metadata', 'drive.metadata.readonly',
    })
