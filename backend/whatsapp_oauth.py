"""Direct, private WhatsApp requests for hosted OAuth onboarding."""
import re

PROVIDERS = {
    'clickup': ('ClickUp', r'click *up'),
    'googlecalendar': ('Google Agenda', r'google +(?:agenda|calendar)|agenda(?: +do +google)?|calendário'),
    'googlesheets': ('Google Sheets', r'google +(?:sheets|planilhas)|sheets|planilhas?(?: +do +google)?'),
    'googledrive': ('Google Drive', r'google +drive|drive'),
    'gmail': ('Gmail', r'gmail|google +mail'),
    'slack': ('Slack', r'slack'),
    'notion': ('Notion', r'notion'),
    'github': ('GitHub', r'git *hub'),
    'hubspot': ('HubSpot', r'hub *spot'),
}

_START = re.compile(r'^(?:steve[, ]+)?(?:por favor[, ]+)?', re.IGNORECASE)
_LINK = re.compile(
    r'^(?:(?:quero|queremos|vamos|preciso|pode|consegue) +)?(?:re)?conect(?:ar|e|a)\b'
    r'|^(?:(?:pode +)?(?:me +)?(?:mande|manda|mandar|envie|enviar|passe|passa|passar) +(?:o +)?)?'
    r'link\b.*\b(?:conexão|(?:re)?conectar|autorização|autorizar)\b',
    re.IGNORECASE,
)
_STATUS = re.compile(
    r'^(?:já +)?(?:autorizei|conectei|reconectei)(?: +(?:o|a|meu|minha))?(?: +[^,;.!?]+)?[.!?]?$'
    r'|^(?:confira|verifique|confirme|veja)\b.*\b(?:conexão|autorização|(?:conectad[oa]))\b'
    r'|^(?:ele |ela |o |a )?.{0,40}\b(?:já |ainda )?(?:está|tá) +conectad[oa]\??$',
    re.IGNORECASE,
)
_DISCONNECT = re.compile(r'^confirmo +desconectar +(?:a +|o +)?(.+?)[.!]?$', re.IGNORECASE)
_ASK_DISCONNECT = re.compile(r'^(?:(?:quero|vamos|pode) +)?(?:desconect(?:ar|e)|trocar +(?:a )?conta)\b', re.IGNORECASE)


def direct_request(message):
    message = _START.sub('', message.strip(), count=1)
    requested = [toolkit for toolkit, (_, aliases) in PROVIDERS.items()
                 if re.search(r'\b(?:' + aliases + r')\b', message, re.IGNORECASE)]
    if (confirmed := _DISCONNECT.fullmatch(message)):
        alias = confirmed[1].strip()
        for toolkit, (_, aliases) in PROVIDERS.items():
            if re.fullmatch(aliases, alias, re.IGNORECASE):
                return ('disconnect', toolkit)
        return None
    if _ASK_DISCONNECT.match(message):
        return ('ask_disconnect', requested[0] if len(requested) == 1 else None)
    if _LINK.match(message):
        return ('link', requested[0] if len(requested) == 1 else None)
    if _STATUS.search(message):
        # A compound action after consent belongs to the normal agent flow.
        if re.search(r'\b(?:criar|crie|edite|editar|alterar|atualizar|agendar|agende|enviar)\b', message, re.IGNORECASE):
            return None
        if len(requested) > 1:
            return ('ask_status', None)
        if requested or re.fullmatch(
                r'(?:já +)?(?:autorizei|conectei|reconectei)|(?:confira|verifique|confirme|veja) +a +conexão',
                message.rstrip('.!?'), re.IGNORECASE):
            return ('status', requested[0] if requested else None)
    return None
