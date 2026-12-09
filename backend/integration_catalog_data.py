"""Public browsing suggestions, separate from configured tenant connections.

Names/slugs checked against https://composio.dev/toolkits on 2026-11-18.
These entries never authorize a connection; live metadata is the authority.
"""
import json
from uuid import NAMESPACE_URL, uuid5

CATALOG = {
    'whatsapp': ('WhatsApp', 'channel'),
    'gmail': ('Gmail', 'composio'),
    'googlecalendar': ('Google Agenda', 'composio'),
    'googledrive': ('Google Drive', 'composio'),
    'slack': ('Slack', 'composio'),
    'notion': ('Notion', 'composio'),
    'github': ('GitHub', 'composio'),
    'hubspot': ('HubSpot', 'composio'),
}

# Each provider slug was verified against GET /api/v3.1/toolkits?category=....
# The categories endpoint returns an unpaginated taxonomy with many duplicates.
CATALOG_CATEGORIES = {
    'collaboration': ('team-collaboration', 'Comunicação e colaboração'),
    'productivity': ('productivity', 'Projetos e produtividade'),
    'crm': ('crm', 'Vendas e CRM'),
    'marketing': ('marketing', 'Marketing e redes sociais'),
    'finance': ('payment-processing', 'Financeiro e contabilidade'),
    'support': ('customer-support', 'Atendimento ao cliente'),
    'ecommerce': ('ecommerce', 'Comércio eletrônico'),
    'hr': ('human-resources', 'Pessoas e recrutamento'),
    'developer-tools': ('developer-tools', 'Desenvolvimento e infraestrutura'),
    'analytics': ('analytics', 'Dados e indicadores'),
    'design': ('images-&-design', 'Design e criação'),
    'scheduling': ('scheduling-&-booking', 'Agenda e reuniões'),
    'documents': ('file-management-&-storage', 'Documentos e arquivos'),
    'ai': ('artificial-intelligence', 'Inteligência artificial'),
}
CATALOG_AREA_BY_PROVIDER = {slug: area for area, (slug, _) in CATALOG_CATEGORIES.items()}

SUGGESTIONS = (
    ('gmail', 'Gmail', ['collaboration'], ['OAUTH2']),
    ('googlecalendar', 'Google Calendar', ['scheduling'], ['OAUTH2']),
    ('googledrive', 'Google Drive', ['documents'], ['OAUTH2']),
    ('googlesheets', 'Google Sheets', ['productivity'], ['OAUTH2']),
    ('googledocs', 'Google Docs', ['documents'], ['OAUTH2']),
    ('outlook', 'Outlook', ['collaboration'], ['OAUTH2']),
    ('microsoft_teams', 'Microsoft teams', ['collaboration'], ['OAUTH2']),
    ('slack', 'Slack', ['collaboration'], ['OAUTH2']),
    ('discord', 'Discord', ['collaboration'], ['OAUTH2']),
    ('zoom', 'Zoom', ['collaboration'], ['OAUTH2']),
    ('telegram', 'Telegram', ['collaboration'], ['API_KEY']),
    ('notion', 'Notion', ['productivity'], ['OAUTH2', 'API_KEY']),
    ('airtable', 'Airtable', ['productivity'], ['OAUTH2', 'API_KEY']),
    ('trello', 'Trello', ['productivity'], ['OAUTH2']),
    ('asana', 'Asana', ['productivity'], ['OAUTH2']),
    ('clickup', 'Clickup', ['productivity'], ['OAUTH2', 'API_KEY']),
    ('monday', 'Monday', ['productivity'], ['OAUTH2']),
    ('linear', 'Linear', ['productivity'], ['OAUTH2', 'API_KEY']),
    ('todoist', 'Todoist', ['productivity'], ['OAUTH2']),
    ('hubspot', 'HubSpot', ['crm'], ['OAUTH2', 'API_KEY']),
    ('salesforce', 'Salesforce', ['crm'], ['OAUTH2']),
    ('pipedrive', 'Pipedrive', ['crm'], ['OAUTH2', 'API_KEY']),
    ('apollo', 'Apollo', ['crm'], ['API_KEY']),
    ('close', 'Close', ['crm'], ['API_KEY']),
    ('mailchimp', 'Mailchimp', ['marketing'], ['OAUTH2']),
    ('active_campaign', 'Active campaign', ['marketing'], ['API_KEY']),
    ('brevo', 'Brevo', ['marketing'], ['API_KEY', 'OAUTH2']),
    ('klaviyo', 'Klaviyo', ['marketing'], ['API_KEY', 'OAUTH2']),
    ('linkedin', 'Linkedin', ['marketing'], ['OAUTH2']),
    ('twitter', 'Twitter', ['marketing'], ['OAUTH2']),
    ('instagram', 'Instagram', ['marketing'], ['OAUTH2']),
    ('youtube', 'Youtube', ['productivity'], ['OAUTH2']),
    ('googleads', 'Google Ads', ['marketing'], ['OAUTH2']),
    ('stripe', 'Stripe', ['finance'], ['API_KEY', 'OAUTH2']),
    ('paypal', 'Paypal', ['finance'], []),
    ('quickbooks', 'Quickbooks', ['finance'], ['OAUTH2']),
    ('xero', 'Xero', ['finance'], ['OAUTH2']),
    ('ramp', 'Ramp', ['finance'], ['OAUTH2']),
    ('brex', 'Brex', ['finance'], ['OAUTH2', 'API_KEY']),
    ('netsuite', 'Netsuite', ['finance'], ['OAUTH2']),
    ('zendesk', 'Zendesk', ['support'], ['OAUTH2']),
    ('intercom', 'Intercom', ['support'], ['OAUTH2']),
    ('freshdesk', 'Freshdesk', ['support', 'productivity'], ['API_KEY']),
    ('gorgias', 'Gorgias', ['support'], ['API_KEY', 'OAUTH2']),
    ('shopify', 'Shopify', ['ecommerce'], ['OAUTH2']),
    ('bamboohr', 'Bamboohr', ['hr'], ['OAUTH2', 'API_KEY']),
    ('greenhouse', 'Greenhouse', ['hr'], ['OAUTH2']),
    ('lever', 'Lever', ['hr'], ['API_KEY', 'OAUTH2']),
    ('ashby', 'Ashby', ['hr'], ['API_KEY']),
    ('deel', 'Deel', ['hr'], ['OAUTH2']),
    ('workable', 'Workable', ['hr'], ['OAUTH2', 'API_KEY']),
    ('github', 'GitHub', ['developer-tools'], ['OAUTH2']),
    ('gitlab', 'Gitlab', ['developer-tools'], ['OAUTH2']),
    ('bitbucket', 'Bitbucket', ['developer-tools'], ['OAUTH2']),
    ('vercel', 'Vercel', ['developer-tools'], ['OAUTH2', 'API_KEY']),
    ('supabase', 'Supabase', ['developer-tools'], ['OAUTH2', 'API_KEY']),
    ('sentry', 'Sentry', ['developer-tools'], ['OAUTH2']),
    ('datadog', 'Datadog', ['developer-tools'], ['OAUTH2', 'API_KEY']),
    ('pagerduty', 'Pagerduty', ['developer-tools'], ['OAUTH2', 'API_KEY']),
    ('cloudflare', 'Cloudflare', ['developer-tools'], ['API_KEY']),
    ('posthog', 'Posthog', ['analytics'], ['API_KEY']),
    ('mixpanel', 'Mixpanel', ['analytics'], []),
    ('google_analytics', 'Google Analytics', ['analytics'], ['OAUTH2']),
    ('amplitude', 'Amplitude', ['analytics'], ['API_KEY']),
    ('snowflake', 'Snowflake', ['analytics'], ['OAUTH2']),
    ('canva', 'Canva', ['design'], ['OAUTH2']),
    ('figma', 'Figma', ['design'], ['OAUTH2', 'API_KEY']),
    ('miro', 'Miro', ['design'], ['OAUTH2']),
    ('dropbox', 'Dropbox', ['documents'], ['OAUTH2']),
    ('box', 'Box', ['documents'], ['OAUTH2']),
    ('docusign', 'Docusign', ['documents'], ['OAUTH2']),
    ('calendly', 'Calendly', ['scheduling'], ['OAUTH2']),
    ('googlemeet', 'Google Meet', ['collaboration'], ['OAUTH2']),
    ('openai', 'Openai', ['ai'], ['API_KEY']),
    ('perplexityai', 'Perplexityai', ['ai'], ['API_KEY']),
    ('elevenlabs', 'Elevenlabs', ['productivity'], ['API_KEY']),
    ('typeform', 'Typeform', ['productivity'], ['OAUTH2']),
    ('jotform', 'Jotform', ['analytics'], ['API_KEY']),
    ('webflow', 'Webflow', ['design'], ['OAUTH2', 'API_KEY']),
    ('make', 'Make', ['productivity'], ['API_KEY']),
    ('firecrawl', 'Firecrawl', ['analytics'], ['API_KEY']),
    ('tavily', 'Tavily', ['analytics'], ['API_KEY']),
    ('exa', 'Exa', ['analytics'], ['API_KEY']),
)


def catalog_category(value=''):
    if not isinstance(value, str) or value and value not in CATALOG_CATEGORIES:
        raise ValueError('Invalid catalog category')
    return value


def suggested_catalog(scope, query='', cursor=None, category='', page_size=24):
    category = catalog_category(category)
    needle = query.casefold()
    matches = [row for row in SUGGESTIONS if (not category or category in row[2]) and
               (not needle or needle in (' '.join((row[0], row[1], *(CATALOG_CATEGORIES[c][1] for c in row[2])))).casefold())]
    def token(offset):
        return str(uuid5(NAMESPACE_URL, json.dumps(['doers-catalog', *scope, needle, category, offset], ensure_ascii=False)))
    offset = 0
    if cursor:
        offsets = [i for i in range(page_size, len(matches), page_size) if token(i) == cursor]
        if not offsets:
            raise ValueError('Invalid suggestion cursor')
        offset = offsets[0]
    items = [{'id': slug, 'name': name, 'kind': 'composio',
              'description': '', 'categories': categories,
              'auth_schemes': auth, 'managed_auth_schemes': [], 'can_connect': False}
             for slug, name, categories, auth in matches[offset:offset + page_size]]
    return {'items': items, 'next_cursor': token(offset + page_size) if offset + page_size < len(matches) else None,
            'connection_setup': {'configured': False, 'state': 'required', 'reason_code': 'composio_not_configured'}}
