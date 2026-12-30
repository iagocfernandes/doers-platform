"""Which actions of a connected app wait for the person, and how that request is worded.

Reading, creating and editing run at once. Three things wait for a "sim": deleting, moving money and sending or
opening something to people outside the company. An action the provider did not classify waits too.
"""
import re
import unicodedata

from backend.processes import clean

CODES = re.compile(r'\(confirmação ([A-HJ-NP-Z2-9]{6})\)')  # The mark of a request, in the answer the person reads.
READ, CREATE, UPDATE, DESTROY = 'readOnlyHint', 'createHint', 'updateHint', 'destructiveHint'
DELETE, PAY, SEND, ACCESS, UNKNOWN = 'apagar', 'pagar', 'enviar', 'acesso', 'desconhecida'
LABELS = {DELETE: 'apagar', PAY: 'movimentar dinheiro', SEND: 'enviar para outras pessoas',
          ACCESS: 'dar acesso a outras pessoas', UNKNOWN: 'fazer uma ação que o aplicativo não classificou'}
# Conversation inside the company's own workspace. Any other message leaves the company.
INTERNAL = frozenset(('slack', 'slackbot', 'microsoft_teams', 'googlechat', 'google_chat', 'clickup', 'notion', 'asana', 'trello', 'jira',
                      'linear', 'monday', 'basecamp', 'todoist', 'confluence', 'github', 'gitlab', 'bitbucket', 'googledrive', 'googledocs',
                      'googlesheets', 'googleslides', 'one_drive', 'share_point', 'dropbox', 'box', 'figma', 'miro', 'airtable'))
# Whatever is written here is public or reaches customers.
PUBLIC = frozenset(('twitter', 'linkedin', 'facebook', 'instagram', 'youtube', 'tiktok', 'reddit', 'medium', 'threads', 'pinterest',
                    'telegram', 'twilio', 'sendgrid', 'resend', 'postmark', 'mailgun', 'mailchimp', 'brevo', 'klaviyo', 'instantly',
                    'lemlist', 'googleads', 'metaads', 'wordpress', 'webflow', 'ghost', 'buffer', 'hootsuite'))
MONEY = frozenset(('stripe', 'paypal', 'square', 'razorpay', 'mercadopago', 'mercado_pago', 'wise', 'brex', 'ramp', 'plaid', 'coinbase',
                   'binance', 'adyen', 'braintree', 'gocardless', 'paystack', 'flutterwave', 'lemon_squeezy', 'gumroad', 'chargebee'))
READING = frozenset(('GET', 'LIST', 'SEARCH', 'FETCH', 'FIND', 'RETRIEVE', 'READ', 'COUNT', 'EXPORT', 'DOWNLOAD', 'LOOKUP', 'DESCRIBE',
                     'VIEW', 'CHECK', 'AGGREGATE', 'QUERY', 'BATCHGET', 'WATCH', 'PREVIEW', 'VALIDATE', 'ABOUT'))
DELETING = frozenset(('DELETE', 'DELETES', 'REMOVE', 'TRASH', 'ERASE', 'PURGE', 'DESTROY', 'CLEAR', 'EMPTY', 'WIPE', 'REVOKE', 'CANCEL',
                      'UNSHARE', 'DROP', 'TRUNCATE', 'BATCHCLEAR', 'EXPUNGE', 'TERMINATE', 'DEACTIVATE', 'UNPUBLISH'))
PAYING = frozenset(('PAY', 'PAYMENT', 'PAYMENTS', 'PAYOUT', 'PAYOUTS', 'CHARGE', 'CHARGES', 'REFUND', 'REFUNDS', 'PURCHASE', 'BUY',
                    'WITHDRAW', 'WITHDRAWAL', 'DEPOSIT', 'TRANSFER', 'TRANSFERS', 'BILLING', 'CREDIT', 'TRADE', 'BID'))
SENDING = frozenset(('SEND', 'SENDS', 'RESEND', 'REPLY', 'FORWARD', 'FORWARDING', 'PUBLISH', 'TWEET', 'BROADCAST', 'CROSSPOST', 'SMS', 'DIAL', 'NOTIFY',
                     'OUTBOUND', 'INVITE', 'INVITES', 'INVITEE', 'INVITATION', 'INVITATIONS', 'VACATION',
                     'ENROLL', 'BOOKING', 'BOOKINGS', 'REGISTRANT', 'REGISTRANTS'))
# Together, these reach people later: a contact in an e-mail sequence, a page with a date to go live.
LATER = (({'SEQUENCE', 'SEQUENCES'}, {'ADD', 'ACTIVATE', 'START'}), ({'SCHEDULE'}, {'POST', 'PAGE', 'EMAIL', 'CAMPAIGN'}))
INVITING = frozenset(('INVITE', 'INVITES', 'INVITATION', 'INVITATIONS'))
# Answers there go to the customer, unless marked as private.
HELPDESK = frozenset(('zendesk', 'freshdesk', 'freshservice', 'intercom', 'gorgias', 'help_scout', 'front', 'crisp', 'chatwoot'))
ANSWERS = frozenset(('comment', 'comments', 'body', 'message', 'html_body', 'reply'))
CALLING = frozenset(('MAKE', 'START', 'PHONE', 'OUTBOUND', 'INITIATE', 'PLACE'))
SHARING = frozenset(('SHARE', 'SHARED', 'SHARES', 'SHARING', 'ACCESS', 'GRANT', 'GRANTS', 'GUEST', 'GUESTS', 'CREDENTIALS', 'PASSWORD', 'SSO', 'PERMISSION', 'PERMISSIONS', 'COLLABORATOR', 'COLLABORATORS', 'WEBHOOK', 'WEBHOOKS', 'ACL', 'ROLE', 'ROLES',
                     'PUBLIC', 'VISIBILITY', 'TOKEN', 'SECRET', 'SECRETS', 'OWNERSHIP'))
# Being a member opens a place to someone; the same word also names who does a card or whose photo it is.
MEMBERS, JOINING = frozenset(('MEMBER', 'MEMBERS')), frozenset(('ADD', 'CREATE', 'INSERT', 'BOARDS', 'TEAM', 'GROUP', 'CHANNEL', 'FILE', 'FOLDER', 'BATCH'))
ENTERING = (({'USER', 'USERS'}, {'ADD'}), ({'MEMBERSHIP'}, {'CREATE', 'UPDATE', 'MODIFY', 'ADD'}), ({'ADMIN', 'OWNER'}, {'SET'}))
PERSONAL = frozenset(('CARD', 'CARDS', 'TASK', 'ISSUE', 'STAR', 'STARS', 'BACKGROUND', 'BACKGROUNDS', 'PREFS', 'PREF', 'EMOJI', 'STICKER', 'SEARCH', 'SEARCHES',
                      'PROFILE', 'PHOTO', 'AVATAR'))
# Runs whatever the arguments say, so the name says nothing about the effect.
OPEN_ENDED = frozenset(('SQL', 'GRAPHQL', 'EXECUTE', 'EXEC', 'SCRIPT', 'PROXY', 'COMMAND', 'EVAL'))
KEYS, KEY_KINDS = frozenset(('KEY', 'KEYS')), frozenset(('API', 'SSH', 'DEPLOY', 'GPG', 'SIGNING'))
RECIPIENTS = re.compile(r'(?:^|_)(?:to|cc|bcc|recipients?|attendees?|invitees?|guests?|signers?|forward)(?:_|$)|recipient|attendee|invitee')
CONTENT = {'subject': 'Assunto', 'title': 'Título', 'summary': 'Título', 'name': 'Nome', 'body': 'Texto', 'message': 'Texto', 'text': 'Texto',
           'content': 'Texto', 'message_body': 'Texto', 'html': 'Texto', 'amount': 'Valor', 'currency': 'Moeda', 'quantity': 'Quantidade',
           'channel': 'Canal', 'start_datetime': 'Início', 'end_datetime': 'Fim', 'url': 'Endereço', 'role': 'Papel', 'type': 'Tipo'}
MAX_FIELDS, MAX_VALUE, MAX_NAMES = 12, 400, 12

YES = frozenset(('sim', 's', 'ss', 'pode', 'podes', 'confirmo', 'confirmado', 'confirma', 'ok', 'okay', 'autorizo', 'autorizado', 'claro', 'yes',
                 'envia', 'envie', 'manda', 'mande', 'faz', 'faca', 'pague'))
# "Já está paga" says it is done, so neither those words nor "paga" are part of a yes.
FRIENDLY = re.compile('[🙏😊😀😄🙂😉❤🎉🚀💪🤝\ufe0f\u200d\U0001f3fb-\U0001f3ff]')
# "Pode apagar" about a message to send means the opposite of a yes.
UNDO = frozenset(('apagar', 'excluir'))
AROUND = frozenset(('enviar', 'mandar', 'fazer', 'apagar', 'excluir', 'pagar', 'publicar', 'seguir', 'compartilhar', 'por',
                    'favor', 'pf', 'pfv', 'obrigado', 'obrigada', 'valeu', 'isso', 'mesmo', 'certo', 'perfeito', 'beleza', 'blz', 'tudo', 'todos',
                    'todas', 'com', 'certeza', 'steve', 'snoop', 'ta', 'bom', 'bem', 'agora'))


def agreed(text, kinds=()):
    """True only for a plain yes. "Sim, mas muda o assunto" is a new request, not a yes."""
    if not isinstance(text, str) or len(text) > 120 or '?' in text:
        return False
    text = FRIENDLY.sub(' ', re.sub('[👍✅👌]', ' sim ', text))
    text = unicodedata.normalize('NFKD', text.casefold())
    text = ''.join(char for char in text if not unicodedata.combining(char))
    if re.search(r'''[^\w\s.,!;:()*"'“”-]''', text):  # Any other sign may be a no, such as 👎 or 🚫.
        return False
    words = set(re.findall(r'\w+', text))
    return bool(words & YES) and words <= YES | AROUND and (not words & UNDO or set(kinds) == {DELETE})


def recipients(arguments):
    """The people an action reaches: addresses and phones under a field named for them, at any depth."""
    found = []

    def walk(value, name, inside):
        inside = inside or bool(RECIPIENTS.search(re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', name).lower()))
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, str(key), inside)
        elif isinstance(value, list):
            for item in value:
                walk(item, '', inside)
        elif inside and isinstance(value, str) and ('@' in value or value.strip().startswith('+')):
            found.append(value.strip())
    walk(arguments, '', False)
    return list(dict.fromkeys(found))


def _discards(value, toolkit=''):
    """An edit that is a deletion: the trash of Gmail, Outlook, Drive and Notion (where archiving is the same thing), a whole sheet."""
    names = ('trashed', 'intrash', 'deleted', 'isdeleted', 'deletesheet') + (('archived', 'archive') if toolkit == 'notion' else ())
    if isinstance(value, dict):
        return any(re.sub('[^a-z]', '', str(key).lower()) in names and item not in (None, False, '')
                   or _discards(item, toolkit) for key, item in value.items())
    if isinstance(value, list):
        return any(_discards(item, toolkit) for item in value)
    return isinstance(value, str) and (value == 'TRASH' or value.lower() in ('deleteditems', 'recoverableitemsdeletions'))


def classify(tool, arguments):
    """None when the action runs at once, or the reason why it waits."""
    toolkit, tags = tool['toolkit'], set(tool['tags'])
    words = tool['slug'].upper().split('_')
    prefix = toolkit.upper().replace('-', '_').split('_')
    # The name of the app may itself hold one of these words, as "sendgrid" does not but "chat_public" would.
    words = words[len(prefix):] if words[:len(prefix)] == prefix else words[1:]
    words = set(words)
    changing = tags & {CREATE, UPDATE, DESTROY}
    if READ in tags and not changing and not words & DELETING and (words & READING or not words & (PAYING | SENDING | SHARING | OPEN_ENDED)):
        return None
    if DESTROY in tags or words & DELETING or _discards(arguments, toolkit) or toolkit == 'notion' and 'ARCHIVE' in words and arguments.get('archive') is not False:
        return DELETE
    if toolkit in MONEY or 'BUDGET' in words and toolkit in PUBLIC or {'APP', 'SUBSCRIPTION'} <= words:
        return PAY
    if (words & SHARING or words & KEYS and words & KEY_KINDS or words & MEMBERS and words & JOINING and not words & PERSONAL
            or 'TRANSFER' in words and toolkit in INTERNAL or any(words & one and words & other for one, other in ENTERING)):
        return ACCESS
    if words & PAYING:
        return PAY
    draft = 'DRAFT' in words and not words & {'SEND', 'PUBLISH'}
    if toolkit in PUBLIC and not draft:
        return SEND
    if toolkit not in INTERNAL and not draft and (
            words & SENDING or recipients(arguments) or 'CALL' in words and words & CALLING or arguments.get('status') == 'sent'
            or any(words & one and words & other for one, other in LATER)):
        return SEND
    if 'SMS' in words or toolkit in HELPDESK and 'NOTE' not in words and set(arguments) & ANSWERS and arguments.get('private') is not True and arguments.get('public') is not False:
        return SEND
    if words & INVITING or 'PUBLISH' in words:
        return ACCESS
    if not changing or words & OPEN_ENDED:
        return UNKNOWN
    return None


def _plain(value, limit=MAX_VALUE):
    """One line of text that cannot end the item, start a link or pass for the words of the panel."""
    text = ('sim' if value else 'não') if isinstance(value, bool) else str(value)
    text = ''.join(' ' if ord(char) < 32 or unicodedata.category(char) in ('Cc', 'Cf', 'Zl', 'Zp') else char for char in text)
    text = ' '.join(re.sub(r'[*_`<>\[\]|#~\\]', ' ', text).split()).replace('MEDIA:', 'MEDIA ')
    # Nor for the mark of a request, which is how a later yes finds what it is about.
    text = re.sub(r'\([(\s]*(?=confirmação)', '', text, flags=re.I)
    return text if len(text) <= limit else text[:limit].rstrip() + f'… (mais {len(text) - limit} caracteres)'


def _fields(arguments):
    """(name, value) of every filled field, people and money first, long text last."""
    rows = []

    def walk(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, path + [str(key)])
        elif isinstance(value, list) and any(isinstance(item, (dict, list)) for item in value):
            for index, item in enumerate(value, 1):
                walk(item, path + [str(index)])
        elif value not in (None, '', [], {}):
            shown = value if not isinstance(value, list) else \
                ', '.join(_plain(item, 80) for item in value[:MAX_NAMES]) + (f' e mais {len(value) - MAX_NAMES}' if len(value) > MAX_NAMES else '')
            rows.append((path, shown))
    walk(arguments, [])

    def order(row):
        name = '_'.join(row[0]).lower()
        return (0 if RECIPIENTS.search(name) else 1 if 'amount' in name or 'currency' in name else 2 if row[0][-1].lower() in ('subject', 'title', 'summary', 'name')
                else 4 if len(str(row[1])) > 120 else 3)
    return sorted(rows, key=order)


def wording(kind, app, tool, arguments, note, code):
    """What the person reads before the yes. Written here, from the real arguments; only the note comes from the agent."""
    lines = [f'**Confirme: {LABELS[kind]}** (confirmação {code})', f'- Aplicativo: {_plain(app, 60)} · {_plain(tool["name"], 80)}']
    people = recipients(arguments)
    if people:
        lines.append('- Para: ' + ', '.join(_plain(person, 80) for person in people[:MAX_NAMES])
                     + (f' e mais {len(people) - MAX_NAMES}' if len(people) > MAX_NAMES else ''))
    # Already named above. A field for people with anything else in it, such as an internal code, stays in the list.
    named = {_plain(person, 80) for person in people}
    rows = [(path, value) for path, value in _fields(arguments) if not (len(people) <= MAX_NAMES and set(str(value).split(', ')) <= named)]
    for path, value in rows[:MAX_FIELDS]:
        name = CONTENT.get(path[-1].lower()) or _plain(' '.join(path).replace('_', ' '), 60)
        lines.append(f'- {name}: {_plain(value)}')
    if len(rows) > MAX_FIELDS:
        lines.append(f'- E mais {len(rows) - MAX_FIELDS} campos.')
    if kind == SEND and not people and not any(path[-1].lower() in CONTENT for path, _ in rows):
        lines.append('- Atenção: o conteúdo não aparece aqui. Confira no aplicativo antes de responder.')
    if note:
        lines.append(f'- O agente explica: “{_plain(note, 200)}”')
    # The panel hides a whole line with a password or key in it. The person is told so instead of approving with a piece missing.
    # A field called MEDIA would leave as if it were a file of the answer.
    lines = [line.replace('MEDIA:', 'MEDIA ') for line in lines]
    for index, line in enumerate(lines):
        if index and clean(line) != line:
            told = f'{line.split(":")[0]}: contém o que parece ser uma senha ou chave, que não é mostrada aqui.'
            lines[index] = '- Um campo contém o que parece ser uma senha ou chave, que não é mostrada aqui.' if clean(told) != told else told
    return '\n'.join(lines)
