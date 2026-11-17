import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { JSDOM } from 'jsdom';
import { renderIntegrationBrand } from '../dist/integration-brand.js';

const ids = ['gmail', 'googlecalendar', 'googledrive', 'slack', 'notion', 'github', 'hubspot', 'whatsapp', 'trello', 'asana', 'airtable', 'outlook', 'linear', 'clickup', 'api', 'mcp'];
for (const id of ids) {
  const document = new JSDOM(renderIntegrationBrand({id})).window.document;
  const img = document.querySelector('img');
  assert.equal(document.body.children.length, 1);
  assert.ok(img.alt && img.classList.contains('integration-brand'));
  assert.match(img.getAttribute('src'), /^\.\/assets\/integrations\/[a-z]+\.svg$/);
  const svg = await readFile(new URL('../dist/' + img.getAttribute('src'), import.meta.url), 'utf8');
  assert.match(svg, /^<svg\b/);
  assert.doesNotMatch(svg, /<script|<foreignObject|\son\w+=|(?:href|src)=/i);
}
for (const value of ['<img src=x onerror=alert(1)>', '../../evil', '__proto__', 'https://evil.test/x.svg']) {
  const html = renderIntegrationBrand({id: value, name: value, icon: value});
  assert.ok(!html.includes(value));
  assert.match(html, /integrations\/api\.svg/);
  assert.equal(new JSDOM(html).window.document.querySelectorAll('img').length, 1);
}
assert.match(renderIntegrationBrand({id:'unknown', kind:'mcp'}), /integrations\/mcp\.svg/);
assert.match(renderIntegrationBrand(null), /integrations\/api\.svg/);
console.log('Integration brands: local assets, accessibility and unsafe inputs verified.');
