"""Safe display labels for scopes returned by an active OAuth account."""
import re


GOOGLE_AUTH = 'https://www.googleapis.com/auth/'
GOOGLE_IDENTITY_SCOPES = frozenset((
    'openid', 'email', 'profile', GOOGLE_AUTH + 'userinfo.email', GOOGLE_AUTH + 'userinfo.profile',
))

# Match complete provider scope names. Permissions that differ in reach have
# distinct labels (for example, selected Drive files versus all Drive files).
SCOPE_LABELS = {
    'gmail': {
        'https://mail.google.com/': 'Acesso total a e-mails, inclusive exclusão permanente',
        GOOGLE_AUTH + 'gmail.modify': 'Ler, enviar e organizar e-mails',
        GOOGLE_AUTH + 'gmail.readonly': 'Ler e-mails',
        GOOGLE_AUTH + 'gmail.send': 'Enviar e-mails',
        GOOGLE_AUTH + 'gmail.compose': 'Gerenciar rascunhos e enviar e-mails',
        GOOGLE_AUTH + 'gmail.insert': 'Adicionar e-mails à caixa de entrada',
        GOOGLE_AUTH + 'gmail.labels': 'Gerenciar marcadores',
        GOOGLE_AUTH + 'gmail.metadata': 'Ler metadados de e-mails',
        GOOGLE_AUTH + 'gmail.settings.basic': 'Gerenciar configurações e filtros de e-mail',
        GOOGLE_AUTH + 'gmail.settings.sharing': 'Gerenciar configurações de compartilhamento de e-mail',
    },
    'googlecalendar': {
        GOOGLE_AUTH + 'calendar': 'Gerenciar agendas, eventos e compartilhamento',
        GOOGLE_AUTH + 'calendar.readonly': 'Consultar agendas',
        GOOGLE_AUTH + 'calendar.events': 'Ler e editar eventos',
        GOOGLE_AUTH + 'calendar.events.readonly': 'Ler eventos',
        GOOGLE_AUTH + 'calendar.events.owned': 'Gerenciar eventos de agendas próprias',
        GOOGLE_AUTH + 'calendar.events.owned.readonly': 'Ler eventos de agendas próprias',
        GOOGLE_AUTH + 'calendar.app.created': 'Criar agendas secundárias e gerenciar seus eventos',
        GOOGLE_AUTH + 'calendar.freebusy': 'Consultar a própria disponibilidade',
        GOOGLE_AUTH + 'calendar.events.freebusy': 'Consultar disponibilidade em agendas acessíveis',
        GOOGLE_AUTH + 'calendar.calendarlist': 'Gerenciar inscrições em agendas',
        GOOGLE_AUTH + 'calendar.calendarlist.readonly': 'Listar agendas assinadas',
        GOOGLE_AUTH + 'calendar.calendars': 'Gerenciar propriedades das agendas',
        GOOGLE_AUTH + 'calendar.calendars.readonly': 'Consultar propriedades das agendas',
        GOOGLE_AUTH + 'calendar.settings.readonly': 'Consultar configurações da agenda',
        GOOGLE_AUTH + 'calendar.acls': 'Gerenciar compartilhamento de agendas próprias',
        GOOGLE_AUTH + 'calendar.acls.readonly': 'Consultar compartilhamento de agendas próprias',
    },
    'googlesheets': {
        GOOGLE_AUTH + 'spreadsheets': 'Ler e editar planilhas',
        GOOGLE_AUTH + 'spreadsheets.readonly': 'Ler planilhas',
        GOOGLE_AUTH + 'drive': 'Localizar e gerenciar arquivos no Drive',
        GOOGLE_AUTH + 'drive.readonly': 'Localizar e ler arquivos no Drive',
        GOOGLE_AUTH + 'drive.file': 'Gerenciar arquivos compartilhados com o app',
    },
    'googledrive': {
        GOOGLE_AUTH + 'drive': 'Gerenciar todos os arquivos do Drive',
        GOOGLE_AUTH + 'drive.readonly': 'Ler e baixar todos os arquivos do Drive',
        GOOGLE_AUTH + 'drive.file': 'Criar arquivos e gerenciar arquivos compartilhados com o app',
        GOOGLE_AUTH + 'drive.metadata': 'Ler e editar metadados dos arquivos',
        GOOGLE_AUTH + 'drive.metadata.readonly': 'Ler metadados dos arquivos',
        GOOGLE_AUTH + 'drive.appdata': 'Gerenciar dados internos do app no Drive',
        GOOGLE_AUTH + 'drive.appfolder': 'Gerenciar dados internos do app no Drive',
    },
    'slack': {
        'chat:write': 'Enviar mensagens',
        'chat:write.public': 'Enviar mensagens em canais públicos sem entrar neles',
        'channels:read': 'Consultar canais públicos',
        'channels:history': 'Ler mensagens de canais públicos',
        'channels:manage': 'Gerenciar canais públicos',
        'groups:read': 'Consultar canais privados acessíveis',
        'groups:history': 'Ler mensagens de canais privados acessíveis',
        'groups:write': 'Gerenciar canais privados acessíveis',
        'im:read': 'Consultar metadados de mensagens diretas',
        'im:history': 'Ler mensagens diretas acessíveis',
        'im:write': 'Iniciar conversas diretas',
        'mpim:history': 'Ler mensagens diretas em grupo acessíveis',
        'mpim:read': 'Consultar conversas diretas em grupo',
        'mpim:write': 'Iniciar conversas diretas em grupo',
        'users:read': 'Consultar membros do workspace',
        'users:read.email': 'Consultar e-mails dos membros',
        'files:read': 'Ler arquivos compartilhados com o app',
        'files:write': 'Enviar e gerenciar arquivos do app',
        'reactions:read': 'Consultar reações',
        'reactions:write': 'Adicionar ou remover reações próprias',
        'search:read': 'Buscar mensagens e arquivos acessíveis',
    },
    'github': {
        'repo': 'Ler e gerenciar repositórios públicos e privados',
        'public_repo': 'Ler e gerenciar repositórios públicos',
        'repo:status': 'Ler e atualizar status de commits',
        'repo_deployment': 'Ler e atualizar status de implantações',
        'delete_repo': 'Excluir repositórios administráveis',
        'workflow': 'Gerenciar arquivos de workflows do GitHub Actions',
        'read:org': 'Consultar organizações e equipes',
        'write:org': 'Gerenciar membros e projetos das organizações',
        'admin:org': 'Administrar organizações e equipes',
        'read:project': 'Consultar projetos do GitHub',
        'project': 'Ler e editar projetos do GitHub',
        'gist': 'Criar e editar gists',
        'notifications': 'Consultar e gerenciar notificações',
        'user': 'Ler e editar o perfil do GitHub',
        'read:user': 'Ler o perfil do GitHub',
        'user:email': 'Consultar e-mails da conta GitHub',
        'user:follow': 'Seguir ou deixar de seguir usuários',
    },
    'hubspot': {
        'crm.objects.contacts.read': 'Consultar contatos do CRM',
        'crm.objects.contacts.write': 'Gerenciar contatos do CRM',
        'crm.objects.companies.read': 'Consultar empresas do CRM',
        'crm.objects.companies.write': 'Gerenciar empresas do CRM',
        'crm.objects.deals.read': 'Consultar negócios do CRM',
        'crm.objects.deals.write': 'Gerenciar negócios do CRM',
        'crm.objects.owners.read': 'Consultar responsáveis do CRM',
        'tickets': 'Acessar tickets do CRM',
    },
}

# Supabase scopes are groups on the Management API. A read scope for a feature
# does not imply access to underlying customer data, such as rows or files.
SUPABASE_AREAS = {
    'projects': 'Projetos',
    'organizations': 'Organizações',
    'database': 'Banco de dados',
    'auth': 'Configuração de autenticação',
    'secrets': 'Segredos do projeto',
    'storage': 'Configuração do Storage',
    'edge_functions': 'Edge Functions',
    'environment': 'Branches',
    'domains': 'Domínios',
    'rest': 'Configuração da API REST',
    'analytics': 'Analytics e logs',
}
SUPABASE_ACCESS = {'read': 'leitura', 'write': 'escrita', 'read:write': 'leitura e escrita'}
SUPABASE_SCOPES = frozenset(f'{area}:{mode}' for area in SUPABASE_AREAS for mode in ('read', 'write'))
ALLOWED_LABELS = {toolkit: frozenset(labels.values()) for toolkit, labels in SCOPE_LABELS.items()}
ALLOWED_LABELS['supabase'] = frozenset(
    f'{name} ({access})' for name in SUPABASE_AREAS.values() for access in SUPABASE_ACCESS.values()
)


def granted_permissions(toolkit, account):
    """Project only token evidence from the already identity-checked account."""
    if toolkit not in ALLOWED_LABELS:
        return {}
    config, state = account['auth_config'], account.get('state')
    if (not isinstance(state, dict) or state.get('authScheme') != 'OAUTH2' or
            config.get('auth_scheme', 'OAUTH2') != 'OAUTH2' or account.get('authScheme', 'OAUTH2') != 'OAUTH2' or
            account.get('is_disabled', False) is not False or config.get('is_disabled', False) is not False):
        return {}
    value = state.get('val')
    if not isinstance(value, dict) or value.get('status', 'ACTIVE') != 'ACTIVE':
        return {}
    scope = value.get('scope')
    if not isinstance(scope, str) or not 0 < len(scope) <= 4096 or not scope.isascii() or not scope.isprintable():
        return {}
    # OAuth commonly uses spaces, while some providers return comma-separated scopes.
    tokens = re.split(r'[ ,]+', scope.strip(' ,'))
    if tokens == [''] or len(tokens) > 128:
        return {}
    scopes = set(tokens)
    if toolkit == 'supabase':
        labels = []
        for area, name in SUPABASE_AREAS.items():
            access = ':'.join(mode for mode in ('read', 'write') if f'{area}:{mode}' in scopes)
            if access:
                labels.append(f'{name} ({SUPABASE_ACCESS[access]})')
        unknown = scopes - SUPABASE_SCOPES
    else:
        mapping = SCOPE_LABELS[toolkit]
        labels = list(dict.fromkeys(label for token, label in mapping.items() if token in scopes))
        unknown = scopes - mapping.keys()
        if toolkit in ('gmail', 'googlecalendar', 'googledrive', 'googlesheets'):
            unknown -= GOOGLE_IDENTITY_SCOPES
        elif toolkit == 'hubspot':
            unknown.discard('oauth')
        elif toolkit == 'github':
            unknown.discard('offline_access')
    if labels or unknown:
        return {'account_permissions': labels, 'account_permissions_partial': bool(unknown)}
    return {}


def public_permissions(toolkit, row):
    """Revalidate the finite label list at the panel API boundary."""
    allowed = ALLOWED_LABELS.get(toolkit, ())
    labels = row.get('account_permissions')
    partial = row.get('account_permissions_partial', False)
    if (not allowed or not isinstance(labels, list) or len(labels) > len(allowed) or
            type(partial) is not bool or (not labels and not partial) or
            any(not isinstance(label, str) or label not in allowed for label in labels)):
        return {}
    result = {'permissions': list(dict.fromkeys(labels))}
    if partial:
        result['permissions_partial'] = True
    return result
