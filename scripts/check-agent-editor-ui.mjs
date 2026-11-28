import assert from 'node:assert/strict';
import {mountAgentEditor} from '../dist/agent-editor.js';
const {JSDOM} = await import(process.env.DOERS_UI_DOM_MODULE || 'jsdom');
const dom = new JSDOM('<div id="host"></div>', {url: 'https://office.test/', pretendToBeVisual: true});
global.document = dom.window.document;global.window = dom.window;
const host = document.querySelector('#host');
const flush = async () => {for (let i = 0; i < 12; i++) await Promise.resolve();};
let state = {revision: 4, capabilities: {edit: true, create: true, integrations: true}, profiles: [{id: 'default', name: 'Steve', role: 'Líder', department: 'Operações', soul: 'Instruções originais', revision: 1, visible: true, integrations: [], integration_status: 'pending'}, {id: 'ana', name: 'Ana', role: 'Designer', soul: 'Criar interfaces', revision: 2, visible: true, integrations: [], integration_status: 'unavailable'}], integration_catalog: [{source_profile_id: 'default', server_name: 'figma', label: 'Figma', importable: true}, {source_profile_id: 'ana', server_name: 'drive', label: 'Drive', importable: false, reason: 'Origem indisponível'}]};
const calls = [], profileEvents = [], areaEvents = [];
let failure = null;
const editor = mountAgentEditor(host, {onProfileChange: id => profileEvents.push(id), onOpenArea: (area, id) => areaEvents.push({area, id}), onAction: async (action, payload) => {
  calls.push({action, payload});
  if (failure) throw failure;
  if (action === 'save') state = {...state, profiles: state.profiles.map(p => p.id === payload.profile_id ? {...p, ...payload.changes, revision: p.revision + 1} : p)};
  if (action === 'create') state = {...state, profiles: [...state.profiles, {...payload, id: 'new-agent', revision: 1, visible: true, integrations: []}]};
  if (action === 'start_only_steve') state = {...state, profiles: state.profiles.map(p => ({...p, visible: p.id === 'default'}))};
  if (action === 'restore_team') state = {...state, profiles: state.profiles.map(p => ({...p, visible: true}))};
  return structuredClone(state);
}});
const input = (name, value) => {const control = host.querySelector(`[name="${name}"]`); control.value = value; control.dispatchEvent(new dom.window.Event('input', {bubbles: true})); return control;};
const click = selector => {assert(host.querySelector(selector), selector);host.querySelector(selector).click();};
editor.update(structuredClone(state));
assert.equal(host.querySelector('[name="department"]'), null);
assert(!Object.hasOwn(editor.getAssistantContext().fields, 'department'));
await assert.rejects(editor.applyAssistantProposal({kind: 'profile_update', values: {department: 'Vendas'}}, editor.getAssistantContext()), {code: 'no_changes'});
assert.equal(calls.length, 0);
assert(!host.textContent.includes('null'), 'optional children never become literal null text');
assert(host.querySelector('[name="visible"]').disabled, 'Steve always remains visible');
assert.equal(host.querySelector('[name="soul"]').maxLength, 12000);
click('[data-tab="appearance"]');assert.equal(host.querySelector('[data-current-color][data-appearance-key="pants"]').getAttribute('aria-pressed'), 'true', 'non-palette saved colors remain visibly selected');click('[data-tab="identity"]');
assert.equal(host.querySelector('[name="name"]').value, 'Steve');
assert.equal(host.textContent.includes('null'), false, 'optional children never become literal null text');
assert.equal(host.querySelector('[name="visible"]').disabled, true, 'Steve always remains visible');
assert.equal(host.querySelector('[name="soul"]').maxLength, 12000);
const soul = input('soul', '<img src=x onerror="window.pwned=1">\nUse texto como instrução.');
soul.focus();soul.setSelectionRange(5, 10);
state = {...state, revision: 5}; editor.update(structuredClone(state));
assert.equal(host.querySelector('[name="soul"]'), soul, 'polling keeps the compose node');
assert.equal(document.activeElement, soul);assert.equal(soul.selectionStart, 5);
assert.equal(host.querySelectorAll('img').length, 0, 'SOUL is text, never interpreted as HTML');
click('[data-profile-id="ana"]');assert.equal(profileEvents.at(-1), 'ana');click('[data-open-area="memory"]');assert.deepEqual(areaEvents.at(-1), {area: 'memory', id: 'ana'}); input('role', 'Diretora de design');
click('[data-profile-id="default"]');assert.equal(host.querySelector('[name="soul"]').value, soul.value, 'drafts survive profile changes');
click('[data-ae="save"]'); await flush();assert.equal(calls.at(-1).payload.revision, 1);assert.equal(calls.at(-1).payload.changes.soul, soul.value);assert.equal(host.querySelector('[data-ae="pending"]').textContent, 'Tudo salvo');
assert(!Object.hasOwn(calls.at(-1).payload.changes, 'department'));
assert.equal(state.profiles[0].department, 'Operações');
click('[data-profile-id="ana"]');assert.equal(host.querySelector('[name="role"]').value, 'Diretora de design');
state = {...state, profiles: state.profiles.map(p => p.id === 'ana' ? {...p, revision: 3} : p)};editor.update(structuredClone(state));assert.equal(host.querySelector('[data-ae="conflict"]').hidden, false);
failure = {status: 409};click('[data-ae="save"]');await flush();assert(host.querySelector('.ae-status').textContent.includes('outra sessão'));assert.equal(host.querySelector('[name="role"]').value, 'Diretora de design');failure = null;
click('[data-ae="discard"]');assert.equal(host.querySelector('[name="role"]').value, 'Designer');
input('soul', 'Rascunho de instruções preservado');
click('[data-tab="appearance"]');
assert.equal(host.querySelector('[data-category="outfit"]').getAttribute('aria-pressed'), 'true');
click('[data-category="hair"]'); assert.equal(host.querySelector('[data-category="hair"]').getAttribute('aria-pressed'), 'true');
assert.equal(host.querySelector('[data-appearance-key="hairstyle"]').closest('.ae-category-content').hidden, false);
assert.equal(host.querySelector('[data-appearance-key="outfit"]').closest('.ae-category-content').hidden, true);
click('[data-category="face"]'); assert.equal(host.querySelector('[data-appearance-key="accessory"]').closest('.ae-category-content').hidden, false);
click('[data-category="outfit"]');
const originalColors = Object.fromEntries([...host.querySelectorAll('input[type="color"]')].map(input => [input.name, input.value]));
assert.equal(host.querySelectorAll('[data-appearance-key="outfit"]').length, 7, 'all outfits are available');
assert.equal(host.querySelectorAll('[data-appearance-key="hairstyle"]').length, 7, 'all hairstyles are available');
assert.equal(host.querySelectorAll('[data-appearance-key="accessory"]').length, 4);
assert.equal(host.querySelectorAll('[data-appearance-key="headwear"]').length, 3);
assert.equal(host.querySelectorAll('[data-appearance-key="beard"]').length, 4);
click('[data-appearance-key="headwear"][data-appearance-value="cap"]');
click('[data-appearance-key="accessory"][data-appearance-value="glasses"]');
click('[data-appearance-key="beard"][data-appearance-value="full"]');
for (const key of ['headwear', 'accessory', 'beard']) assert.equal(host.querySelector(`[data-appearance-key="${key}"][aria-pressed="true"]`).dataset.appearanceValue, {headwear: 'cap', accessory: 'glasses', beard: 'full'}[key], 'independent choices combine');
click('[data-ae="restore-appearance"]');
const originalCalls = calls.length;
const originalStage = host.querySelector('[data-ae="character-preview"]');
click('[data-ae="randomize"]');for (const palette of host.querySelectorAll('.ae-swatches')) assert.equal(palette.querySelectorAll('[aria-pressed="true"]').length, 1, 'every randomized color has exactly one selected swatch');assert.equal(calls.length, originalCalls, 'randomize never saves');assert.equal(host.querySelector('[data-ae="character-preview"]'), originalStage, 'randomize updates the existing preview mount');
click('[data-ae="restore-appearance"]');assert.deepEqual(Object.fromEntries([...host.querySelectorAll('input[type="color"]')].map(input => [input.name, input.value])), originalColors, 'appearance restore uses the saved baseline');
click('[data-appearance-key="outfit"][data-appearance-value="hoodie"]');assert.equal(calls.length, originalCalls);
click('[data-tab="identity"]');assert.equal(originalStage.childNodes.length, 0, 'leaving appearance disposes its preview');assert.equal(host.querySelector('[name="name"]').value, 'Ana');assert.equal(host.querySelector('[name="soul"]').value, 'Rascunho de instruções preservado');click('[data-open-area="intelligence"]');assert.deepEqual(areaEvents.at(-1), {area: 'intelligence', id: 'ana'});assert.equal(host.querySelector('[name="soul"]').value, 'Rascunho de instruções preservado', 'opening an area does not reset the editor draft');
click('[data-tab="appearance"]');assert.equal(host.querySelector('[data-appearance-value="hoodie"]').getAttribute('aria-pressed'), 'true', 'outfit draft survives tabs');const shirt = input('shirt', '#aabbcc');assert.equal(shirt.value, '#aabbcc');assert(host.querySelector('[data-ae="character-preview"] svg'));
click('[data-tab="integrations"]');assert.equal(host.querySelector('[data-integration="drive"]').disabled, true);assert.equal(host.querySelector('[data-integration="figma"]').disabled, false);
click('[data-integration="figma"]');
click('[data-tab="appearance"]');const callsBeforeRandom = calls.length;click('[data-ae="randomize"]');assert.equal(calls.length, callsBeforeRandom);input('shirt', '#aabbcc');
click('[data-appearance-key="headwear"][data-appearance-value="cap"]');click('[data-appearance-key="accessory"][data-appearance-value="glasses"]');click('[data-appearance-key="beard"][data-appearance-value="full"]');click('[data-tab="integrations"]');assert(host.querySelector('[data-integration="figma"]').checked, 'randomize preserves the integration draft');click('[data-ae="save"]');await flush();assert.deepEqual(calls.at(-1).payload.changes.integrations, [{source_profile_id: 'default', server_name: 'figma'}]);assert.equal(calls.at(-1).payload.changes.appearance.shirt, '#aabbcc');assert.equal(calls.at(-1).payload.changes.appearance.headwear, 'cap');assert.equal(calls.at(-1).payload.changes.appearance.accessory, 'glasses');assert.equal(calls.at(-1).payload.changes.appearance.beard, 'full');assert(!host.querySelector('.ae-integration-status').textContent.includes('Conectado'));
click('[data-ae="new"]');input('name', '<script>Agente</script>');input('role', 'Pesquisa');input('soul', 'Perfil novo.');click('[data-tab="appearance"]');click('[data-appearance-key="outfit"][data-appearance-value="suit"]');input('shirt', '#123456');click('[data-tab="identity"]');click('[data-ae="save"]');await flush();assert.equal(calls.at(-1).action, 'create');assert.equal(profileEvents.at(-1), 'new-agent', 'created and saved agents synchronize the outer agent selector');assert.equal(calls.at(-1).payload.appearance.outfit, 'suit');assert.equal(calls.at(-1).payload.appearance.shirt, '#123456');assert.deepEqual(calls.at(-1).payload.integrations, []);assert.equal(calls.at(-1).payload.revision, state.revision);assert(!('history' in calls.at(-1).payload));assert.equal(host.querySelector('[data-ae="title"]').textContent, '<script>Agente</script>');assert.equal(host.querySelectorAll('script').length, 0);
click('[data-ae="start_only_steve"]');assert.equal(calls.at(-1).action, 'create', 'team mode requires explicit confirmation');[...host.querySelectorAll('.ae-team-confirm button')].find(b => b.textContent === 'Confirmar').click();await flush();assert.equal(calls.at(-1).action, 'start_only_steve');assert.equal(state.profiles.filter(p => p.visible).length, 1);assert(host.querySelector('[data-ae="restore_team"]'));
click('[data-ae="restore_team"]');[...host.querySelectorAll('.ae-team-confirm button')].find(b => b.textContent === 'Confirmar restauração').click();await flush();assert(state.profiles.every(p => p.visible));
state = {...state, capabilities: {edit: false, create: false, integrations: false}};editor.update(structuredClone(state));assert(host.querySelector('[name="name"]').disabled);assert(host.querySelector('[data-ae="save"]').disabled);assert(host.querySelector('[data-ae="new"]').disabled);
click('[data-tab="identity"]');host.querySelector('[data-tab="identity"]').dispatchEvent(new dom.window.KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}));assert.equal(document.activeElement.dataset.tab, 'appearance');assert.equal(host.querySelector('[data-tab="appearance"]').getAttribute('aria-selected'), 'true');
editor.destroy();assert.equal(host.innerHTML, '');
const second = mountAgentEditor(host, {selectedProfile: 'ana', onAction: async () => {throw {status: 409, code: 'profile_limit'};}});
state = {...state, capabilities: {edit: true, create: true, integrations: true}, profiles: state.profiles.map(p => p.id === 'ana' ? {...p, integration_status: 'legacy', capabilities: {edit: true, integrations: false}, verification: {builtin_policy: 'verified', mcp_connections: 'not_verified'}} : p)};
second.update(structuredClone(state));assert.equal(host.querySelector('[name="name"]').value, 'Ana', 'initial selection comes from office context');
click('[data-tab="integrations"]');assert.equal(host.querySelector('.ae-integration-status').textContent, 'Configuração anterior');assert(host.querySelector('[data-integration="figma"]').disabled);assert(host.textContent.includes('conexões externas ainda não foram verificadas'));
click('[data-ae="new"]');input('name', 'Outro');input('role', 'Pesquisa');click('[data-ae="save"]');await flush();assert(host.querySelector('.ae-status').textContent.includes('10 agentes visíveis'));assert(!host.querySelector('.ae-status').textContent.includes('profile_limit'));second.destroy();
const solo = mountAgentEditor(host, {});
solo.update({capabilities: {edit: true, create: true}, profiles: [{id: 'default', name: 'Steve', role: 'Líder', revision: 1}]});
assert.equal(host.querySelector('.ae-team-tools').children.length, 0, 'single Steve has no redundant team composition action');
assert(host.querySelector('[data-ae="new"]'), 'creating an agent remains available');
solo.update({capabilities: {edit: true, create: true}, restore_available: true, profiles: [{id: 'default', name: 'Steve', role: 'Líder', revision: 1}]});
assert(host.querySelector('[data-ae="restore_team"]'), 'restoration remains available for a single visible profile');
solo.destroy();
let limitedState = {
  capabilities: {edit: true, create: false, integrations: false},
  profiles: [{id: 'default', name: 'Marina', role: '', soul: 'Persona original', revision: 1, capabilities: {edit: true}, editable_fields: ['appearance']}]
};
const limitedCalls = [];
const limited = mountAgentEditor(host, {onAction: async (action, payload) => {
  limitedCalls.push({action, payload});
  limitedState.profiles[0] = {...limitedState.profiles[0], ...payload.changes, revision: payload.revision + 1};
  return structuredClone(limitedState);
}});
limited.update(structuredClone(limitedState));
for (const name of ['name', 'role', 'soul', 'visible']) assert(host.querySelector(`[name="${name}"]`).disabled, name);
assert(host.querySelector('[data-ae="new"]').disabled);
input('soul', 'Edição bloqueada');
assert.equal(limited.getAssistantContext().fields.soul, 'Persona original');
assert.deepEqual(limited.getAssistantContext().editable_fields, ['appearance']);
await assert.rejects(limited.applyAssistantProposal({
  kind: 'profile_update', values: {soul: 'Edição bloqueada', appearance: {shirt: '#123456'}}
}, limited.getAssistantContext()), {code: 'read_only'});
assert.equal(limitedCalls.length, 0);
click('[data-tab="appearance"]');
assert(!host.querySelector('[data-ae="randomize"]').disabled);
assert(!host.querySelector('[data-appearance-key="gender"]'), 'a broker without avatar_styles uses the previous wardrobe');
input('shirt', '#123456');
click('[data-ae="save"]');
await flush();
assert.equal(limitedCalls[0].action, 'save');
assert.deepEqual(Object.keys(limitedCalls[0].payload.changes), ['appearance']);
assert.equal(limitedCalls[0].payload.revision, 1);
assert.equal(limitedState.profiles[0].appearance.shirt, '#123456');
assert(!Object.hasOwn(limitedCalls[0].payload.changes.appearance, 'gender'), 'the older broker receives only the previous fields');
assert.equal(host.querySelector('[data-ae="pending"]').textContent, 'Tudo salvo');
assert.equal(host.querySelector('[name="shirt"]').value, '#123456');
await limited.applyAssistantProposal({
  kind: 'profile_update', values: {appearance: {outfit: 'hoodie'}}
}, limited.getAssistantContext());
assert.equal(limitedCalls[1].payload.revision, 2);
assert.equal(limitedState.profiles[0].appearance.outfit, 'hoodie');
assert.equal(limitedState.profiles[0].appearance.shirt, '#123456');
limitedState = {...limitedState, capabilities: {...limitedState.capabilities, avatar_styles: true}};
limited.update(structuredClone(limitedState));
const choice = (key, value) => '[data-appearance-key="' + key + '"][data-appearance-value="' + value + '"]';
assert.equal(host.querySelector(choice('gender', 'classic')).getAttribute('aria-pressed'), 'true');
assert.deepEqual([...host.querySelectorAll('[data-appearance-key="gender"]')].map(control => control.getAttribute('aria-label')), ['Masculino', 'Feminino']);
assert(!host.querySelector(choice('sleeves', 'short')), 'avatar_styles alone keeps the prior wardrobe protocol');
click(choice('gender', 'feminine'));
assert.equal(limited.getAssistantContext().fields.appearance.outfit, 'hoodie', 'gender preserves the current clothing');
click('[data-appearance-preset="Executiva"]');
assert.equal(limited.getAssistantContext().fields.appearance.outfit, 'blazer');
assert.equal(limited.getAssistantContext().fields.appearance.hairstyle, 'bun');
click('[data-category="face"]');
click(choice('makeup', 'lipstick'));
click('[data-category="accessories"]');
assert.equal(host.querySelector(choice('jewelry', 'hoops')).closest('.ae-category-content').hidden, false);
click(choice('jewelry', 'hoops'));
click(choice('accessory', 'glasses'));
click('[data-category="outfit"]');
click(choice('outfit', 'dress'));
assert.equal(limitedCalls.length, 2, 'new wardrobe choices only update the draft');
click('[data-ae="save"]');
await flush();
const {gender, outfit, hairstyle, makeup, jewelry, accessory, sleeves} = limitedCalls[2].payload.changes.appearance;
assert.deepEqual({gender, outfit, hairstyle, makeup, jewelry, accessory}, {gender: 'feminine', outfit: 'dress', hairstyle: 'bun', makeup: 'lipstick', jewelry: 'hoops', accessory: 'glasses'});
assert.equal(sleeves, undefined, 'avatar_styles never sends the v2 fields');
assert.equal(host.querySelector('[data-ae="pending"]').textContent, 'Tudo salvo');

const previous = {gender: 'neutral', outfit: 'dress', beard: 'short', makeup: 'blush', shirt: '#473422'};
limitedState = {
  ...limitedState, capabilities: {edit: true, avatar_wardrobe: true},
  profiles: [{...limitedState.profiles[0], revision: limitedState.profiles[0].revision + 1, appearance: previous}],
};
limited.update(structuredClone(limitedState));
assert.equal(host.querySelector(choice('gender', 'classic')).getAttribute('aria-pressed'), 'true', 'the old alias selects Masculino');
assert.equal(host.querySelector(choice('outfit', 'dress')).getAttribute('aria-pressed'), 'true', 'saved clothing stays selected even outside its usual options');
assert(!host.querySelector(choice('outfit', 'skirt')), 'additional feminine pieces stay out of the masculine wardrobe');
assert(!host.querySelector(choice('makeup', 'lipstick')), 'a saved blush only exposes that blush and the removal option');
assert.equal(host.querySelector(choice('makeup', 'blush')).getAttribute('aria-pressed'), 'true');
assert.equal(host.querySelector('[data-ae="pending"]').textContent, 'Tudo salvo');
assert(host.querySelector('[data-ae="save"]').disabled);
assert.equal(limitedCalls.length, 3, 'mounting or changing the capability never submits the saved avatar');
click(choice('gender', 'feminine'));
assert(!host.querySelector(choice('beard', 'full')), 'a deliberate gender change clears the masculine-only beard');
assert(host.querySelector(choice('outfit', 'blouse')));
assert(!host.querySelector(choice('outfit', 'suit')));
click(choice('gender', 'classic'));
assert(!host.querySelector(choice('makeup', 'blush')), 'selecting Masculino again clears makeup');
click('[data-appearance-preset="Nico"]');
assert.equal(host.querySelector('[data-appearance-preset="Nico"]').getAttribute('aria-pressed'), 'true');
assert.deepEqual(
  Object.fromEntries(['gender','outfit','shirt','pants','hairstyle','beard','accessory','sleeves'].map(key => [key, limited.getAssistantContext().fields.appearance[key]])),
  {gender: 'classic', outfit: 'scrubs', shirt: '#343b43', pants: '#404f67', hairstyle: 'short', beard: 'full', accessory: 'sunglasses', sleeves: 'original'},
);
click(choice('sleeves', 'rolled'));
click('[data-category="accessories"]');
click(choice('arm_accessory', 'watch'));
click('[data-category="bottom"]');
click(choice('bottom', 'shorts'));
click(choice('footwear', 'sneakers'));
input('shoe_color', '#112233');
assert.equal(limitedCalls.length, 3, 'the look and independent adjustments only change the draft');
click('[data-ae="save"]');
await flush();
const expanded = limitedCalls[3].payload.changes.appearance;
assert.deepEqual(
  Object.fromEntries(['gender','outfit','sleeves','arm_accessory','bottom','footwear','shoe_color'].map(key => [key, expanded[key]])),
  {gender: 'classic', outfit: 'scrubs', sleeves: 'rolled', arm_accessory: 'watch', bottom: 'shorts', footwear: 'sneakers', shoe_color: '#112233'},
);
assert.equal(host.querySelector('[data-ae="pending"]').textContent, 'Tudo salvo');
limitedState = {...limitedState, capabilities: {...limitedState.capabilities, edit: false}};
limited.update(structuredClone(limitedState));
assert(host.querySelector(choice('gender', 'feminine')).disabled, 'new wardrobe choices respect existing write permissions');
assert(host.querySelector(choice('footwear', 'boots')).disabled);
limited.destroy();

const fazenda = {
  capabilities: {edit: true, create: false, visibility: false},
  chat_unavailable: 'O chat da Fazenda ainda precisa de autorização e configuração de IA.',
  profiles: [
    {id: 'default', name: 'João', role: 'Responsável', revision: 1},
    {id: 'manejo', name: 'Manejo', role: 'Assistente', soul: 'Você é Manejo.', required_soul_marker: 'Manejo', revision: 1, capabilities: {chat: true}},
    {id: 'arquivo', name: 'Arquivo', role: 'Consulta', revision: 1, visible: false, capabilities: {chat: true}},
  ],
};
const chatEvents = [];
const existing = mountAgentEditor(host, {
  onConverse: id => chatEvents.push(id),
  onRetry: () => existing.update(fazenda),
  onAction: async () => {throw {status: 400, code: 'profile_soul_identity_required'};},
});
existing.update(null, {error: 'Serviço de perfis indisponível.'});
assert.equal(host.querySelector('.ae-main h2').textContent, 'Não foi possível carregar os agentes');
assert.equal(host.querySelector('.ae-status').textContent, 'Serviço de perfis indisponível.');
assert.equal(host.querySelector('.ae-status').hidden, false);
assert.equal(host.querySelector('.ae-list-empty'), null);
click('[data-ae="retry"]');
assert.equal(host.querySelectorAll('[data-profile-id]').length, 3);
assert.equal(host.querySelector('[name="visible"]'), null);
assert.equal(host.querySelector('[data-ae="start_only_steve"]'), null);
assert.equal(host.querySelector('[data-ae="new"]').disabled, true);
assert.equal(host.querySelector('[data-ae="converse"]').parentElement.hidden, true);
assert.equal(host.querySelector('[data-ae="chat-status"]').textContent, fazenda.chat_unavailable);
click('[data-profile-id="manejo"]');
assert.equal(host.querySelector('[data-ae="converse"]').parentElement.hidden, false);
assert.equal(host.querySelector('[data-ae="chat-status"]').hidden, true);
assert.match(host.querySelector('#ae-field-soul-help').textContent, /Mantenha “Manejo” nas instruções/);
input('soul', 'Instruções sem o nome.');
click('[data-ae="save"]');
await flush();
assert.match(host.querySelector('.ae-status').textContent, /Mantenha o nome indicado/);
assert.equal(host.querySelector('[name="soul"]').value, 'Instruções sem o nome.');
click('[data-ae="converse"]');
click('[data-profile-id="arquivo"]');
assert.equal(host.querySelector('[data-ae="converse"]').parentElement.hidden, true);
click('[data-ae="converse"]');
assert.deepEqual(chatEvents, ['manejo']);
existing.destroy();
console.log('PASS: escaped SOUL and identity; stable drafts, revision conflict and errors; wardrobe/3D preview; capability gates and team mode; existing team retry and scoped conversation; keyboard tabs and cleanup.');
