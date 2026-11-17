// Asset paths and accessible labels are fixed here; catalog data never becomes a URL or markup.
const BRANDS = Object.freeze({
  gmail: ['gmail', 'Gmail'], googlecalendar: ['googlecalendar', 'Google Agenda'],
  googledrive: ['googledrive', 'Google Drive'], slack: ['slack', 'Slack'],
  notion: ['notion', 'Notion'], github: ['github', 'GitHub'], hubspot: ['hubspot', 'HubSpot'],
  whatsapp: ['whatsapp', 'WhatsApp'], trello: ['trello', 'Trello'], asana: ['asana', 'Asana'],
  airtable: ['airtable', 'Airtable'], outlook: ['microsoftoutlook', 'Outlook'],
  microsoftoutlook: ['microsoftoutlook', 'Outlook'], linear: ['linear', 'Linear'], clickup: ['clickup', 'ClickUp'],
  api: ['api', 'API'], mcp: ['mcp', 'MCP']
});

export function renderIntegrationBrand(item) {
  const id = typeof item?.id === 'string' ? item.id.toLowerCase().replace(/[\s_-]/g, '') : '';
  const kind = typeof item?.kind === 'string' ? item.kind.toLowerCase() : '';
  const brand = Object.hasOwn(BRANDS, id) ? BRANDS[id] : (kind === 'mcp' ? BRANDS.mcp : BRANDS.api);
  return `<img class="integration-brand" src="./assets/integrations/${brand[0]}.svg" alt="${brand[1]}" width="32" height="32">`;
}
