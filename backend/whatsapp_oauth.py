"""Direct, private WhatsApp requests for hosted OAuth onboarding."""
from __future__ import annotations

import re
import unicodedata

from backend.integration_catalog_data import SUGGESTIONS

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
ADDITIONAL_PROVIDERS = {**PROVIDERS, 'googlesuper': ('Google Super', r'google +super|google +workspace')}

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
_ACTIVE_INTEGRATIONS = re.compile(
    rf'(?:quais +(?:s[aã]o +)?|{_REQUEST}(?:(?:me +)?(?:list(?:ar|e|a)|mostr(?:ar|e|a)) +))?'
    r'(?:as +|minhas +|as +minhas +)?integra[cç][oõ]es +'
    r'(?:(?:que +)?(?:est[aã]o|t[aã]o|(?:eu +)?tenho) +)?(?:ativas|conectadas)',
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
_INVENTORY_ID = re.compile(
    r'\b(?:[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}|'
    r'(?:ca|ac|auth|conn|connection|ln|req|user)_[a-z0-9_-]+|\d{7,})\b', re.IGNORECASE,
)
ACCOUNT_ALIAS_PATTERN = r'^[a-z0-9][a-z0-9_-]{0,31}$'
_ACCOUNT_ALIAS = re.compile(ACCOUNT_ALIAS_PATTERN)
_ALIAS_SUFFIX = re.compile(r' +(?:com +(?:o +)?apelido|como) +(.+)$', re.IGNORECASE)
_ACCOUNT_PROVIDER = r'(?:do|da|de|no|na|em) +'
_ADD_ACCOUNT = re.compile(
    rf'^{_REQUEST}(?:adicion(?:ar|e|a)|{_CONNECT}) +'
    rf'(?:uma +)?(?:outra +conta|segunda +conta|nova +conta|conta +(?:adicional|extra)) +{_ACCOUNT_PROVIDER}(.+)$',
    re.IGNORECASE,
)
_LIST_ACCOUNTS = re.compile(
    rf'^{_REQUEST}(?:list(?:ar|e|a)|mostr(?:ar|e|a)|quais +s[aã]o) +(?:as +)?contas(?: +adicionais)? +'
    rf'{_ACCOUNT_PROVIDER}(.+)$', re.IGNORECASE,
)
_ACCOUNT_COMMANDS = {
    'disconnect_account': re.compile(rf'^confirmo +desconectar +(?:a +)?conta +(\S+) +{_ACCOUNT_PROVIDER}(.+)$', re.I),
    'ask_disconnect_account': re.compile(
        rf'^{_REQUEST}desconect(?:ar|e|a) +(?:a +)?conta +(\S+) +{_ACCOUNT_PROVIDER}(.+)$', re.I),
    'status_account': re.compile(
        rf'^(?:status +da|(?:j[aá] +)?(?:autorizei|conectei) +(?:a +)?) *conta +(\S+) +{_ACCOUNT_PROVIDER}(.+)$', re.I),
}
ADDITIONAL_ACTIONS = frozenset(('add', 'status_account', 'list_accounts', 'disconnect_account'))
_QUOTES = (('"', '"'), ("'", "'"), ('“', '”'))
_SUPER_TARGET = re.compile(r'\b(?:ao|do|no|pelo|via|em|usando(?: +o)?|com(?: +o)?|use(?: +o)?|para +o) +'
                           r'(?:google +super|googlesuper)\b', re.IGNORECASE)
_NAMED_ACCOUNT_TARGET = re.compile(
    r'\b(?:na|pela|usando +a|com +a|use +a) +conta +(?P<qualifier>(?:de|com) +apelido +)?'
    r'(?:["\'“](?P<quoted>[^"\'”]+)["\'”]|(?P<bare>[a-z0-9][a-z0-9_-]{0,31})(?![\w@-]|\.[\w]))', re.I,
)
_DEFAULT_ACCOUNT_WORDS = frozenset(('do', 'da', 'de', 'com', 'atual', 'principal', 'gmail', 'google', 'conectada'))
_NATURAL_SUPER_PROVIDER = rf'(?:googlesuper|{ADDITIONAL_PROVIDERS["googlesuper"][1]})'
_NATURAL_DISCONNECT_VERB = r'(?:desconect(?:ar|e|a)|desvincul(?:ar|e|a)|remov(?:er|a|e))'
_NATURAL_DISCONNECT_PREFIX = (
    r'(?:(?:eu +)?(?:quero|preciso|gostaria +de)|queremos|vamos|'
    r'(?:voc[eê] +)?(?:pode|poderia|consegue)|d[aá] +para) +'
)
_NATURAL_DISCONNECT = re.compile(
    rf'^(?:{_NATURAL_DISCONNECT_PREFIX})?(?P<verb>{_NATURAL_DISCONNECT_VERB}) +(?P<target>.+)$', re.I,
)
_NATURAL_DISCONNECT_RELATIVE = re.compile(
    rf'^(?P<target>.+) +que +(?:eu +)?(?:quero|preciso|gostaria +de) +(?P<verb>{_NATURAL_DISCONNECT_VERB})$', re.I,
)
_NATURAL_DISCONNECT_TEST_REASON = re.compile(
    r'(?:[.!?,] +|\n+)(?:foi|era) +(?:(?:s[oó]|apenas) +)?um +teste[.!]*$', re.I,
)
_NATURAL_DISCONNECT_PRONOUN = re.compile(r'(?:ele|ela|(?:essa|esta) +(?:conta|conex[aã]o))', re.I)
_NATURAL_ALIAS = r'''(?:[a-z0-9][a-z0-9_-]{0,31}|"[^"]+"|'[^']+'|“[^”]+”)'''
_NATURAL_ACCOUNT_ALIAS = rf'(?:(?P<label>com +(?:o +)?apelido|de +apelido) +)?(?P<alias>{_NATURAL_ALIAS})'
_NATURAL_MAIL_PROVIDER = (
    rf'(?:(?:meu|minha) +)?(?:(?P<super>{_NATURAL_SUPER_PROVIDER})|(?P<gmail>gmail|google +mail)|(?P<email>e-?mail))'
)
_NATURAL_ACCOUNT_TARGETS = (
    re.compile(rf'(?:(?:a|o|meu|minha) +){{0,2}}{_NATURAL_MAIL_PROVIDER}(?: +(?:conta +)?{_NATURAL_ACCOUNT_ALIAS})?', re.I),
    re.compile(
        rf'(?:a +)?(?:minha +)?(?P<account>conta|conex[aã]o)(?: +{_NATURAL_ACCOUNT_ALIAS})? +'
        rf'{_ACCOUNT_PROVIDER}{_NATURAL_MAIL_PROVIDER}', re.I,
    ),
    re.compile(
        rf'(?:a +)?(?:minha +)?(?P<account>conta|conex[aã]o) +{_ACCOUNT_PROVIDER}{_NATURAL_MAIL_PROVIDER}'
        rf' +{_NATURAL_ACCOUNT_ALIAS}', re.I,
    ),
)
# "E-mail" alone can name a message to delete; only Gmail and Google Super name the connection itself.
MAIL_ACCOUNT_TOOLKITS = ('gmail', 'googlesuper')
_NATURAL_NON_ALIAS_WORDS = _DEFAULT_ACCOUNT_WORDS | frozenset((
    'a', 'o', 'as', 'os', 'agora', 'conta', 'conexao', 'essa', 'esta', 'minha', 'meu', 'todas', 'todos',
))
_CONNECT_GREETING = re.compile(r'^(?:(?:oi|ol[aá]|fala|e +a[ií])[,! ]+)?steve[,!: ]+', re.I)
_CONNECT_REQUEST = (
    r'(?:(?:eu +)?(?:quero|queria|preciso|gostaria +de)|queremos|vamos|'
    r'(?:voc[eê] +)?(?:pode|poderia|consegue)) +'
)
_CONNECT_COMMAND = re.compile(
    rf'^(?:{_CONNECT_REQUEST})?(?:te +|me +)?'
    rf'(?P<verb>{_CONNECT}|adicion(?:ar|e|a))(?: +(?P<target>.+))?$', re.I,
)
_CONNECT_INTEGRATION = re.compile(r'^(?:uma +)?(?:nova +)?integra[cç][aã]o(?: +(.+))?$', re.I)
_CONNECT_TOOL = re.compile(r'^(?:(?:a|o|uma?) +)?(?:ferramenta|aplicativo|app|servi[cç]o) +(.+)$', re.I)
_CONNECT_DESTINATION = re.compile(r' +(?:ao|no|pro|para +o) +steve$', re.I)
_CONNECT_STEVE = re.compile(r'^(?:o +)?steve +com +', re.I)
_CONNECT_NEW_ACCOUNT = re.compile(
    rf'^(?:(?:a|uma|minha) +)*(?:(?:outra|segunda|nova|mais +uma) +conta|conta +(?:nova|adicional|extra))'
    rf'(?: +(?:{_ACCOUNT_PROVIDER})?(.+))?$', re.I,
)
_CONNECT_NEW_PROVIDER = re.compile(r'^(?:(?:uma? +)?(?:nov[oa]|outr[oa])|mais +uma?) +(.+)$', re.I)
_CONNECT_ALIAS_LABEL = re.compile(r' +(?:com +(?:o +)?apelido|de +apelido|chamad[oa]) +(.+)$', re.I)
_CONNECT_REASON = re.compile(
    r'(?: *, *| +)(?:pra|para) +(?:a +gente|gente|eu|n[oó]s|poder|fazer|testar|usar|acessar|ler|'
    r'(?:os?|uns?) +testes?)\b[^"\'“”.!?,;:]*$', re.I,
)
_CONNECT_GENERIC = re.compile(
    r'(?:(?:alguma?|uma?|nova|outra) +)*(?:ferramenta|integra[cç][aã]o|aplicativo|app|servi[cç]o|google|crm)',
    re.I,
)
_CONNECT_NONREQUEST = re.compile(
    r'\b(?:funciona|funcionaria|quais?|como|ou +melhor|em +vez|seria +poss[ií]vel|'
    r'e +(?:me|manda|mandar|mostra|mostrar|leia|ler|liste|listar|abre|abrir|faz|fazer)|'
    r'pra|para)\b', re.I,
)
_CONNECT_NONPROVIDER = re.compile(r'^(?:fone|bluetooth|monitor|televis[aã]o|pontos|isso|aquilo)\b', re.I)
_CONNECT_DEFERRED = re.compile(r'\b(?:n[aã]o|nunca|jamais|mas|s[oó] +depois|deixa +pra +depois)\b', re.I)
_CONNECT_QUOTES = re.compile(r'''"[^"]*"|'[^']*'|“[^”]*”''')
_VOICE_CONNECT_GREETING = re.compile(
    r'^(?:(?:oi|ol[aá]|fala)[, ]+)?(?:e +)?(?:[ei]?st[eêi]v[eêi]e?|s[eêi] +v[ií])[,! ]+', re.I,
)
_VOICE_CONNECT_ALIAS = re.compile(r' +(?:com +(?:o +)?(?:[ao] +pelido|apilido))\b', re.I)
_VOICE_ALIAS_ACRONYM = re.compile(r'\b[A-Z]{2,}\b')
_VOICE_CONNECTOR_FRAGMENT = re.compile(
    r'(?i:(?:quero|que +era) +(?:o +)?con{1,2}[ei]ct[ao]r) +([A-Z][a-z][\w-]{3,39})'
)
_WIRED_CONNECTORS = frozenset(('ethernet', 'lightning', 'displayport', 'thunderbolt'))
_PROVIDER_REPLY_NONPROVIDER = re.compile(
    r'(?:sim|ok+|claro|confirmo|certo|obrigad[oa]|valeu|pode|beleza|cancel[aeo]|cancelar|pare|parar|'
    r'esquece|deixa|teste|steve|whatsapp|catalog|planilha|agenda|e-?mail|oi|ol[aá]|nov[oa]|agora|'
    r'hoje|amanh[ãa]|aqui|nenhum[ae]?|qualquer)', re.I,
)
_CATALOG_PROVIDER_NAMES = {name.casefold(): slug for slug, name, *_ in SUGGESTIONS}
_CATALOG_PROVIDER_NAMES.update({slug: slug for slug, *_ in SUGGESTIONS})


def _unquote(value):
    if len(value) >= 2 and (value[0], value[-1]) in _QUOTES:
        return value[1:-1]
    return value


def account_alias(value):
    if not isinstance(value, str):
        return None
    value = _unquote(value)
    if not value.isascii():
        return None
    normalized = value.casefold()
    if _ACCOUNT_ALIAS.fullmatch(normalized) and not _CREDENTIAL.search(normalized):
        return normalized
    return None


def active_integrations_request(message):
    message = ' '.join(message.split()).rstrip('.!?').rstrip()
    message = _START.sub('', message, count=1)
    message = _POLITE_END.sub('', message, count=1)
    return _ACTIVE_INTEGRATIONS.fullmatch(message) is not None


def inventory_name(toolkit, value):
    if toolkit in ADDITIONAL_PROVIDERS:
        return ADDITIONAL_PROVIDERS[toolkit][0]
    if isinstance(value, str) and _BRANDED_DOMAINS.get(value.casefold()) == toolkit:
        return value
    for label in (value, toolkit):
        if (isinstance(label, str) and _NAME_OR_SLUG.fullmatch(label) and any(char.isalpha() for char in label)
                and not _CREDENTIAL.search(label) and not _INVENTORY_ID.search(label)):
            return label.strip()
    return 'Integração'


def inventory_alias(value):
    alias = account_alias(value)
    return alias if alias and not _INVENTORY_ID.search(alias) else None


def natural_additional_disconnect_request(message):
    """Return (provider mentioned, alias candidates, toolkits) for a request to clarify or confirm."""
    message = _CONNECT_GREETING.sub('', message.strip(), count=1)
    message = _START.sub('', message, count=1)
    message = _NATURAL_DISCONNECT_TEST_REASON.sub('', message, count=1)
    message = _POLITE_END.sub('', message.rstrip('.!?').rstrip(), count=1)
    message = ' '.join(message.split())
    request = _NATURAL_DISCONNECT.fullmatch(message) or _NATURAL_DISCONNECT_RELATIVE.fullmatch(message)
    if not request:
        return None
    target = request['target']
    if _NATURAL_DISCONNECT_PRONOUN.fullmatch(target) and not request['verb'].casefold().startswith('remov'):
        return (False, (), ())
    for pattern in _NATURAL_ACCOUNT_TARGETS:
        if match := pattern.fullmatch(target):
            if match['super']:
                toolkits = ('googlesuper',)
            elif match['gmail']:
                toolkits = ('gmail',)
            elif request['verb'].casefold().startswith('remov') and 'account' not in match.groupdict():
                return None
            else:
                toolkits = MAIL_ACCOUNT_TOOLKITS
            raw_alias = match['alias']
            if not raw_alias:
                return (True, (), toolkits)
            alias = account_alias(raw_alias)
            if not alias:
                return None
            if not match['label'] and _unquote(raw_alias) == raw_alias:
                if alias in ('nao', 'nunca', 'jamais') or _OTHER_OBJECT.match(alias):
                    return None
                if alias in _NATURAL_NON_ALIAS_WORDS:
                    return (True, (), toolkits)
            return (True, (alias,), toolkits)
    return None


def additional_account_target(message):
    if _SUPER_TARGET.search(message):
        return True
    for match in _NAMED_ACCOUNT_TARGET.finditer(message):
        alias = account_alias(match['quoted'] or match['bare'])
        if alias and (match['quoted'] or match['qualifier'] or alias not in _DEFAULT_ACCOUNT_WORDS):
            return True
    return False


def _reference(value, providers=PROVIDERS):
    value = _REFERENCE_PREFIX.sub('', value.strip(), count=1)
    value = ' '.join(_unquote(value).split())
    if slug := _BRANDED_DOMAINS.get(value.casefold()):
        return slug
    for toolkit, (_, aliases) in providers.items():
        if value.casefold() == toolkit or re.fullmatch(aliases, value, re.IGNORECASE):
            return toolkit
    if (_NAME_OR_SLUG.fullmatch(value) and any(char.isalpha() for char in value)
            and not _CREDENTIAL.search(value)
            and not _OTHER_OBJECT.match(value) and not _GENERIC_ACCOUNT.fullmatch(value)):
        return value
    return None


def _known_connection_provider(value):
    reference = _reference(value, ADDITIONAL_PROVIDERS)
    if reference in ADDITIONAL_PROVIDERS:
        return reference
    return _CATALOG_PROVIDER_NAMES.get(reference.casefold()) if reference else None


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


def _additional_request(message):
    if match := _ADD_ACCOUNT.fullmatch(message):
        provider = match[1]
        alias = _ALIAS_SUFFIX.search(provider)
        return ('add', _additional_provider(provider[:alias.start()] if alias else provider),
                account_alias(alias[1]) if alias else None)
    if match := _LIST_ACCOUNTS.fullmatch(message):
        return ('list_accounts', _additional_provider(match[1]), None)
    for action, pattern in _ACCOUNT_COMMANDS.items():
        if match := pattern.fullmatch(message):
            return (action, _additional_provider(match[2]), account_alias(match[1]))
    return None


def _additional_provider(value):
    if not (_COMPOUND_TASK.search(value) or _MULTIPLE.search(value) or _ACCOUNT_CONTEXT.search(value)):
        return _reference(value, ADDITIONAL_PROVIDERS)
    return None


def _legacy_direct_request(message):
    message = _START.sub('', message.strip(), count=1)
    clean = _POLITE_END.sub('', message.rstrip('.!?').rstrip(), count=1)
    if additional := _additional_request(clean):
        if additional[0] == 'disconnect_account' and clean != message.rstrip('.!').rstrip():
            return ('ask_disconnect_account', *additional[1:])
        return additional
    if confirmed := _DISCONNECT.fullmatch(message.rstrip('.!').rstrip()):
        if _MULTIPLE.search(confirmed[1]) or _COMPOUND_TASK.search(confirmed[1]) or _POLITE_END.search(confirmed[1]):
            return None
        reference = _reference(confirmed[1])
        return ('disconnect', reference) if reference else None
    message = clean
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


def _connect_command(message):
    clean = ' '.join(message.split()).rstrip('.!?').rstrip()
    clean = _CONNECT_GREETING.sub('', clean, count=1)
    return _POLITE_END.sub('', _START.sub('', clean, count=1), count=1)


def _connect_alias(value):
    value = value.strip()
    name = _unquote(value)
    if _CREDENTIAL.search(name) or (name == value and (_MULTIPLE.search(name) or _COMPOUND_TASK.search(name)
                                                      or _CONNECT_NONREQUEST.search(name))):
        return None
    plain = ''.join(char for char in unicodedata.normalize('NFKD', name) if not unicodedata.combining(char))
    return inventory_alias('-'.join(plain.split()))


def _connection_reference(name):
    # Preserve exact names and slugs for the live resolver. Require a catalog match for ordinary phrases.
    return (not _CONNECT_NONPROVIDER.match(_REFERENCE_PREFIX.sub('', name, count=1))
            and (bool(_known_connection_provider(name)) or ' ' not in name
                 or all(word[0].isupper() for word in re.findall(r'\b[^\W\d_]\w*', name))))


def parse_oauth_provider_reply(text: str) -> str | None:
    """Accept a standalone provider name or slug for exact resolution by the broker."""
    value = ' '.join(text.split()).rstrip('.!').rstrip()
    reference = _reference(value, ADDITIONAL_PROVIDERS)
    if not reference or _CONNECT_GENERIC.fullmatch(reference) or _PROVIDER_REPLY_NONPROVIDER.fullmatch(reference):
        return None
    if known := _known_connection_provider(value):
        return known
    if (not _CONNECT_NONREQUEST.search(reference) and not _CONNECT_DEFERRED.search(reference)
            and not _MULTIPLE.search(reference) and 1 <= len(reference.split()) <= 4
            and _connection_reference(reference) and not _INVENTORY_ID.search(reference)
            and (reference[0].isupper() or '_' in reference or '-' in reference)):
        return reference
    return None


def _connect_target(value):
    value = _CONNECT_REASON.sub('', value or '', count=1)
    value = _CONNECT_DESTINATION.sub('', value, count=1)
    return _CONNECT_STEVE.sub('', value, count=1)


def _connection_request(raw_target, *, adding=False):
    raw_target = raw_target or ''
    if _CONNECT_DEFERRED.search(_CONNECT_QUOTES.sub('', raw_target)):
        return None
    if _CREDENTIAL.search(raw_target):
        return None if adding else ('link', None)
    target = _connect_target(raw_target)
    integration = _CONNECT_INTEGRATION.fullmatch(target)
    if integration:
        target = integration[1] or ''
    if _CONNECT_GENERIC.fullmatch(_REFERENCE_PREFIX.sub('', target, count=1)):
        return ('link', None)
    if tool := _CONNECT_TOOL.fullmatch(target):
        target = tool[1]
    account = _CONNECT_NEW_ACCOUNT.fullmatch(target)
    new_provider = _CONNECT_NEW_PROVIDER.fullmatch(target)
    alias = _CONNECT_ALIAS_LABEL.search(target) or ((account or new_provider) and _ALIAS_SUFFIX.search(target))
    if alias:
        target = _connect_target(target[:alias.start()])
        account = _CONNECT_NEW_ACCOUNT.fullmatch(target)
        new_provider = _CONNECT_NEW_PROVIDER.fullmatch(target)
    if adding and not (integration or account or new_provider or alias or _known_connection_provider(target)):
        return None
    if account or new_provider or alias:
        provider = (account[1] or '') if account else (new_provider[1] if new_provider else target)
        if _CONNECT_NONREQUEST.search(provider) or _COMPOUND_TASK.search(provider):
            return None
        reference = _known_connection_provider(provider) or _additional_provider(provider)
        if new_provider and _GENERIC_ACCOUNT.fullmatch(_REFERENCE_PREFIX.sub('', provider, count=1)):
            return ('link', None)
        if reference and not _connection_reference(reference):
            return None
        return ('add', reference, _connect_alias(alias[1]) if alias else None)
    if _CONNECT_NONREQUEST.search(target):
        return None
    name = _REFERENCE_PREFIX.sub('', target, count=1)
    if not name or _CONNECT_GENERIC.fullmatch(name):
        return ('link', None)
    request = _request_for('link', target)
    return request if request and (not request[1] or _connection_reference(request[1])) else None


def oauth_provider_clarification(text: str) -> bool:
    """Recognize a missing provider without treating a credential or invalid name as a reply prompt."""
    clean = _connect_command(text)
    command = _CONNECT_COMMAND.fullmatch(clean)
    link = _LINK_FOR_CONNECTION.fullmatch(clean)
    if not (command or link) or direct_request(text) != ('link', None):
        return False
    target = (command['target'] if command else link[1]) or ''
    if _CREDENTIAL.search(target) or re.search(r'[@:/]', target):
        return False
    target = _connect_target(target)
    if integration := _CONNECT_INTEGRATION.fullmatch(target):
        target = integration[1] or ''
    name = _REFERENCE_PREFIX.sub('', target, count=1)
    if not name or _GENERIC_ACCOUNT.fullmatch(name) or _CONNECT_GENERIC.fullmatch(name):
        return True
    parts = _MULTIPLE.split(name)
    return len(parts) > 1 and all(parse_oauth_provider_reply(part) for part in parts)


def voice_connection_needs_clarification(transcript: str) -> bool:
    """Flag uncertain OAuth entities in speech without repairing names or granting consent."""
    clean = _connect_command(transcript)
    command_text = _VOICE_CONNECT_GREETING.sub('', clean, count=1)
    if fragment := _VOICE_CONNECTOR_FRAGMENT.fullmatch(command_text):
        name = fragment[1]
        return (not transcript.rstrip().endswith('?') and name.casefold() not in _WIRED_CONNECTORS
                and bool(_reference(name)) and not _known_connection_provider(name))
    if command := _CONNECT_COMMAND.fullmatch(command_text):
        target = command['target'] or ''
        adding = command['verb'].casefold().startswith('adicion')
    elif link := _LINK_FOR_CONNECTION.fullmatch(command_text):
        target, adding = link[1] or '', False
    else:
        return False
    if _CREDENTIAL.search(target) or re.search(r'[@:/]', target):
        return False
    if _CONNECT_DEFERRED.search(_CONNECT_QUOTES.sub('', target)):
        return False

    target = _connect_target(target)
    if _COMPOUND_TASK.search(_CONNECT_QUOTES.sub('', target)):
        return False
    broken_alias = _VOICE_CONNECT_ALIAS.search(target)
    labeled_alias = _CONNECT_ALIAS_LABEL.search(target) or _ALIAS_SUFFIX.search(target)
    if adding and not (broken_alias or labeled_alias or _CONNECT_NEW_ACCOUNT.fullmatch(target)
                       or _CONNECT_INTEGRATION.fullmatch(target)):
        return False
    if broken_alias:
        target = target[:broken_alias.start()]
    request = _connection_request(target, adding=adding and not broken_alias)
    if not request:
        return False
    if command_text != clean or broken_alias:
        return True
    if request[1] and not _known_connection_provider(request[1]):
        return True
    return bool(request[0] == 'add' and labeled_alias
                and (not request[2] or _VOICE_ALIAS_ACRONYM.search(labeled_alias[1])))


def direct_request(message, *, natural_connections=True):
    if natural_connections:
        clean = _connect_command(message)
        if (_ADD_DRIVE.fullmatch(clean) and not (_COMPOUND_TASK.search(clean) or _CREDENTIAL.search(clean)
                                               or _CONNECT_DEFERRED.search(clean))
                and not _CONNECT_NONREQUEST.search(_connect_target(clean))):
            return ('link', 'googledrive')
        if command := _CONNECT_COMMAND.fullmatch(clean):
            return _connection_request(command['target'], adding=command['verb'].casefold().startswith('adicion'))
        if link := _LINK_FOR_CONNECTION.fullmatch(clean):
            return _connection_request(link[1])
    return _legacy_direct_request(message)
