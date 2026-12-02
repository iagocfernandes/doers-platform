"""Direct, private WhatsApp requests for hosted OAuth onboarding."""
import re

PROVIDERS = {
    'clickup': ('ClickUp', r'click *up'),
    'googlecalendar': ('Google Agenda', r'google +(?:agenda|calendar)|agenda(?: +do +google)?|calend[aá]rio'),
    'googlesheets': ('Google Sheets', r'google +(?:sheets|planilhas)|sheets|planilhas?(?: +do +google)?'),
    'googledrive': ('Google Drive', r'google +drive|drive'),
    'gmail': ('Gmail', r'gmail|google +mail'),
    'slack': ('Slack', r'slack'),
    'notion': ('Notion', r'notion'),
    'github': ('GitHub', r'git *hub'),
    'hubspot': ('HubSpot', r'hub *spot'),
}

_START = re.compile(r'^(?:steve[, :]+)?(?:por favor[, :]+)?', re.IGNORECASE)
_POLITE_END = re.compile(r',? +por favor$', re.IGNORECASE)
_REQUEST = r'(?:(?:quero|queremos|vamos|preciso|pode|consegue) +)?'
_CONNECT = r'(?:(?:re)?conect|integr|vincul)(?:ar|e|a)'
_LINK = re.compile(
    rf'^{_REQUEST}(?:(?:te|me) +)?'
    rf'(?:{_CONNECT}|adicion(?:ar|e|a) +(?:uma +)?(?:nova +)?integra[cç][aã]o)(?: +(.+))?$',
    re.IGNORECASE,
)
_LINK_FOR_CONNECTION = re.compile(
    r'^(?:(?:pode +)?(?:me +)?(?:mande|manda|mandar|envie|envia|enviar|passe|passa|passar) +(?:o +)?)?'
    rf'link +(?:(?:para|pra) +(?:{_CONNECT}|autorizar)|de +(?:conex[aã]o|autoriza[cç][aã]o))(?: +(.+))?$',
    re.IGNORECASE,
)
_ADD_DRIVE = re.compile(
    rf'^{_REQUEST}adicion(?:ar|e|a) +'
    r'(?:(?:um|o|outro) +e-?mail(?: +(?:novo|adicional))?(?:, *| +)(?:e +)?o +)?'
    r'(?:o +)?(?:google +drive|drive)(?:[ ,]+(?:da|de|do|dele|dela|com|para|pra)\b.*)?$',
    re.IGNORECASE,
)
_STATUS_CONFIRM = re.compile(r'^(?:j[aá] +)?(?:autorizei|conectei|reconectei)(?: +(.+))?$', re.IGNORECASE)
_STATUS_VERB = r'(?:confira|verifique|verifica|confirme|veja)'
_STATUS_CHECK = re.compile(
    rf'^(?:(?:{_STATUS_VERB} +(?:[ao] +)?|como +(?:est[aá]|t[aá]) +a +)'
    r'(?:conex[aã]o|autoriza[cç][aã]o)|'
    rf'(?:{_STATUS_VERB} +(?:o +)?)?status(?: +da +conex[aã]o)?)(?: +(.+))?$',
    re.IGNORECASE,
)
_STATUS_CONNECTED = re.compile(
    rf'^(?:{_STATUS_VERB} +se +)?(.+?) +(?:(?:j[aá]|ainda) +)?(?:est[aá]|t[aá]) +conectad[oa]$',
    re.IGNORECASE,
)
_DISCONNECT = re.compile(r'^confirmo +desconectar +(.+)$', re.IGNORECASE)
_ASK_DISCONNECT = re.compile(
    rf'^{_REQUEST}(?:desconect(?:ar|e|a)|trocar +(?:(?:a|de) +)?conta)(?: +(.+))?$', re.IGNORECASE,
)

_REFERENCE_PREFIX = re.compile(
    r'^(?:(?:ao|à|do|da|de|no|na|a|com|para|pra) +)?(?:(?:o|a|um|uma) +)?(?:(?:meu|minha) +)?',
    re.IGNORECASE,
)
_ACCOUNT_TARGET = re.compile(
    r'^(?:(?:a|o|uma?|meu|minha|outr[oa]|nov[oa]) +)*conta +(?:do|da|de|no|na|em) +', re.IGNORECASE,
)
_ACCOUNT_CONTEXT = re.compile(
    r'[ ,]+(?:do|da|de|com|em|para|pra) +'
    r'(?:(?:a|o|um|uma|meu|minha|outra|outro|novo|nova) +)*(?:conta|e-?mail|endere[cç]o)\b',
    re.IGNORECASE,
)
_GENERIC_ACCOUNT = re.compile(r'(?:(?:nov[oa]|outr[oa]) +)?(?:e-?mail|conta)(?: +.*)?', re.IGNORECASE)
_COMPOUND_TASK = re.compile(
    r'\b(?:criar|crie|cria|edite|editar|alterar|atualizar|agendar|agende|enviar|envie|remover|excluir|'
    r'(?:as?|umas?|essas?) +tarefas?)\b',
    re.IGNORECASE,
)
_OTHER_OBJECT = re.compile(
    r'^(?:tarefa|compra|pedido|pagamento|cobran[cç]a|despesa|assinatura|or[cç]amento|'
    r'transa[cç][aã]o|transfer[eê]ncia|desconto|proposta|contrato|reembolso|'
    r'cabo|internet|wifi|roteador|impressora)s?\b', re.IGNORECASE,
)
_MULTIPLE = re.compile(r'\s+(?:e|ou)\s+|,\s*', re.IGNORECASE)
_CREDENTIAL = re.compile(
    r'(?:^|[\W_])(?:(?:senha|password|token|bearer|secret|api[ _-]?key|chave)(?=$|[\W_])|'
    r'(?:sk|pk|rk|gh[pousr]|github_pat|xox[baprs])[-_]|[a-f0-9]{20,}(?=$|[\W_]))'
    r'|^(?:AIza|eyJ|AKIA|ASIA)[A-Za-z0-9_-]{12,}$',
    re.IGNORECASE,
)
_NAME_OR_SLUG = re.compile(r"[\w &+()'’\-]{1,100}")
_BRANDED_DOMAINS = {'monday.com': 'monday'}


def _reference(value):
    value = _REFERENCE_PREFIX.sub('', value.strip(), count=1)
    if len(value) >= 2 and (value[0], value[-1]) in (('"', '"'), ("'", "'"), ('“', '”')):
        value = value[1:-1]
    value = ' '.join(value.split())
    if slug := _BRANDED_DOMAINS.get(value.casefold()):
        return slug
    for toolkit, (_, aliases) in PROVIDERS.items():
        if value.casefold() == toolkit or re.fullmatch(aliases, value, re.IGNORECASE):
            return toolkit
    if (_NAME_OR_SLUG.fullmatch(value) and any(char.isalpha() for char in value)
            and not _CREDENTIAL.search(value)
            and not _OTHER_OBJECT.match(value) and not _GENERIC_ACCOUNT.fullmatch(value)):
        return value
    return None


def _request_for(action, value):
    if value is None:
        return (action, None)
    if _COMPOUND_TASK.search(value):
        return None
    value = _ACCOUNT_TARGET.sub('', value, count=1)
    value = _ACCOUNT_CONTEXT.split(value, maxsplit=1)[0]
    if _OTHER_OBJECT.match(_REFERENCE_PREFIX.sub('', value, count=1)):
        return None
    parts = _MULTIPLE.split(value)
    if len(parts) > 1:
        references = [_reference(part) for part in parts]
        if not all(references):
            return None
        if len(set(references)) > 1:
            return ('ask_status' if action == 'status' else action, None)
        return (action, references[0])
    reference = _reference(value)
    if reference or action != 'status':
        return (action, reference)
    return None


def direct_request(message):
    message = _START.sub('', message.strip(), count=1)
    if confirmed := _DISCONNECT.fullmatch(message.rstrip('.!').rstrip()):
        if _MULTIPLE.search(confirmed[1]) or _COMPOUND_TASK.search(confirmed[1]) or _POLITE_END.search(confirmed[1]):
            return None
        reference = _reference(confirmed[1])
        return ('disconnect', reference) if reference else None
    message = _POLITE_END.sub('', message.rstrip('.!?').rstrip(), count=1)
    if request := _ASK_DISCONNECT.fullmatch(message):
        return _request_for('ask_disconnect', request[1])
    if request := _LINK.fullmatch(message) or _LINK_FOR_CONNECTION.fullmatch(message):
        return _request_for('link', request[1])
    if _ADD_DRIVE.fullmatch(message) and not _COMPOUND_TASK.search(message):
        return ('link', 'googledrive')
    if request := (_STATUS_CONFIRM.fullmatch(message) or _STATUS_CHECK.fullmatch(message)
                   or _STATUS_CONNECTED.fullmatch(message)):
        return _request_for('status', request[1])
    return None
