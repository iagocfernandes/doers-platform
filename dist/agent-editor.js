import {defaultAgentAppearance, normalizeAgentAppearance, renderAgentAppearancePreview, APPEARANCE_COLORS, APPEARANCE_GENDER_ALIASES, APPEARANCE_OPTIONS, STYLE_APPEARANCE_COLORS, STYLE_APPEARANCE_OPTIONS, LEGACY_APPEARANCE_OPTIONS, randomAgentAppearance, wardrobeChoices} from './agent-appearance.js';
import {renderAgentPortrait,hydrateAgentPortraits} from './agent-portrait.js';
import {mountAgentAvatarPreview} from './agent-avatar-preview.js';
import {mountAgentSetupGuide} from './agent-setup-guide.js';
import {profileAllowsField} from './agent-context.js';

const TABS = [['identity', 'Identidade'], ['appearance', 'Aparência'], ['integrations', 'Integrações']];
const IDENTITY_LIMITS = {name: 120, role: 180, soul: 12000};
const APPEARANCE_LABELS = {
  gender: {classic: 'Masculino', feminine: 'Feminino'},
  outfit: {casual: 'Camiseta', suit: 'Social', hoodie: 'Moletom', polo: 'Polo', jacket: 'Jaqueta', vest: 'Colete', overalls: 'Macacão', dress: 'Vestido', blazer: 'Blazer', cardigan: 'Cardigã', skirt: 'Saia', scrubs: 'Uniforme clínico', streetwear: 'Streetwear', sport: 'Esportivo', denim: 'Jaqueta jeans', linen: 'Camisa de linho', turtleneck: 'Gola alta', blouse: 'Blusa', knit: 'Tricô'},
  hairstyle: {short: 'Curto', long: 'Comprido', bald: 'Sem cabelo', curly: 'Cacheado', bob: 'Chanel', ponytail: 'Rabo de cavalo', mohawk: 'Moicano', bun: 'Coque', braids: 'Tranças', waves: 'Ondulado'},
  headwear: {none: 'Sem chapéu', cap: 'Boné', beanie: 'Gorro'},
  accessory: {none: 'Nenhum', glasses: 'Óculos', sunglasses: 'Óculos escuros', headphones: 'Fones'},
  beard: {none: 'Sem barba', stubble: 'Por fazer', short: 'Curta', full: 'Cheia'},
  makeup: {none: 'Sem maquiagem', blush: 'Blush', lipstick: 'Batom', eyeliner: 'Delineador'},
  jewelry: {none: 'Sem joias', studs: 'Pontos de luz', hoops: 'Argolas', necklace: 'Colar'},
  sleeves: {original: 'Da peça', short: 'Curtas', long: 'Compridas', rolled: 'Dobradas', sleeveless: 'Sem mangas'},
  arm_accessory: {none: 'Nenhum', watch: 'Relógio', bracelet: 'Pulseira', tattoo: 'Tatuagem'},
  bottom: {original: 'Da peça', jeans: 'Jeans', chinos: 'Chino', shorts: 'Shorts', cargo: 'Cargo', leggings: 'Legging'},
  footwear: {original: 'Padrão', sneakers: 'Tênis', high_tops: 'Tênis de cano alto', loafers: 'Mocassim', boots: 'Botas'},
};
const FEMININE_PRESETS = {
  'Elegante': {gender: 'feminine', outfit: 'dress', hairstyle: 'waves', makeup: 'lipstick', jewelry: 'hoops', shirt: '#a080a8', pants: '#343b43'},
  'Executiva': {gender: 'feminine', outfit: 'blazer', hairstyle: 'bun', makeup: 'eyeliner', jewelry: 'studs', shirt: '#343b43', pants: '#565959'},
  'Casual': {gender: 'feminine', outfit: 'cardigan', hairstyle: 'braids', makeup: 'blush', jewelry: 'necklace', shirt: '#b77d77', pants: '#566b80'},
};
const WARDROBE_PRESETS = {
  classic: {
    Nico: {outfit: 'scrubs', hairstyle: 'short', beard: 'full', accessory: 'sunglasses', shirt: '#343b43', pants: '#404f67'},
    Social: {outfit: 'suit', hairstyle: 'short', sleeves: 'long', bottom: 'chinos', footwear: 'loafers', shirt: '#343b43', pants: '#565959'},
    Casual: {outfit: 'linen', hairstyle: 'curly', sleeves: 'rolled', bottom: 'chinos', footwear: 'sneakers', shirt: '#e5dfd1', pants: '#726458', shoe_color: '#ebe6da'},
    Urbano: {outfit: 'streetwear', hairstyle: 'short', headwear: 'beanie', sleeves: 'long', bottom: 'cargo', footwear: 'high_tops', shirt: '#343b43', pants: '#3f4d48', shoe_color: '#ebe6da'},
    Esportivo: {outfit: 'sport', hairstyle: 'short', headwear: 'cap', sleeves: 'short', arm_accessory: 'watch', bottom: 'shorts', footwear: 'sneakers', shirt: '#3b6979', pants: '#343b43', shoe_color: '#ebe6da'},
  },
  feminine: {
    ...FEMININE_PRESETS,
    Descontraída: {outfit: 'knit', hairstyle: 'waves', sleeves: 'rolled', arm_accessory: 'bracelet', bottom: 'jeans', footwear: 'sneakers', shirt: '#b77d77', pants: '#566b80', shoe_color: '#ebe6da'},
  },
};
const NEW = '__new_agent__';
const copy = value => JSON.parse(JSON.stringify(value));
const token = () => globalThis.crypto?.randomUUID?.() || 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, char => {const value = Math.floor(Math.random() * 16); return (char === 'x' ? value : (value & 3) | 8).toString(16);});
const errorText = error => error?.code === 'profile_limit' ? 'O limite de agentes deste escritório foi atingido. A sala comporta até 10 agentes visíveis; desmarque “Presente no escritório” em outro perfil para liberar espaço.' : error?.code === 'invalid_change' ? 'Confira o nome, a função e os campos deste perfil antes de salvar novamente.' : error?.code === 'pending_command' ? 'A alteração anterior ainda precisa ser conferida. Seu rascunho está preservado.' : error?.code === 'profile_unavailable' ? 'O cadastro ainda não foi concluído. Seu rascunho está preservado; tente novamente para concluir.' : error?.code === 'idempotency_conflict' ? 'Esta tentativa pertence a outra alteração. Seu rascunho está preservado; atualize os dados antes de salvar.' : error?.status === 409 ? 'Este agente mudou em outra sessão. Seu rascunho está preservado. Atualize os dados antes de salvar novamente.' : error?.status === 401 ? 'Sua sessão expirou. Entre novamente para continuar.' : error?.status === 403 ? 'Seu acesso não permite esta alteração.' : 'Não foi possível concluir a ação. Seu rascunho está preservado. Tente novamente.';

/** Profile configuration only: conversations, credentials and execution history never enter a draft. */
export function mountAgentEditor(host, {onAction, onNavigate = () => {}, onSaved = () => {}, selectedProfile = null, initialTab = 'identity', onProfileChange = () => {}, onOpenArea = null, onConverse = null, onRetry = null, onGuideRequest = null, onContextChange = null} = {}) {
  const doc = host.ownerDocument;
  let data = {profiles: [], capabilities: {}}, selected = null, tab = ['identity','appearance','integrations'].includes(initialTab)?initialTab:'identity', query = '', loading = false, loadError = '', notice = '', busy = false, disposed = false, pendingTeam = false;
  const drafts = new Map();
  let avatarPreview = null, pendingAppearanceMount = null, appearanceCategory = 'outfit';
  let guide = null, guideOpen = true;
  const el = (tag, attrs = {}, ...children) => {
    const node = doc.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : String(value));
    }
    for (const child of children.flat()) if (child !== null && child !== undefined && child !== false) node.append(typeof child === 'string' ? doc.createTextNode(child) : child);
    return node;
  };
  const button = (text, callback, attrs = {}) => el('button', {type: 'button', class: 'ae-button', onclick: callback, ...attrs}, text);
  const profile = () => data.profiles.find(item => item.id === selected);
  const canSetVisibility = () => data.capabilities?.visibility !== false && profile()?.capabilities?.visibility !== false;
  const canConverse = () => {
    const current = profile();
    return current?.capabilities?.chat === true && current.visible !== false && !current.archived && current.status !== 'archived';
  };
  const supportsAvatarWardrobe = () => data.capabilities?.avatar_wardrobe === true;
  const supportsAvatarStyles = () => supportsAvatarWardrobe() || data.capabilities?.avatar_styles === true;
  const appearanceOptions = () => supportsAvatarWardrobe() ? APPEARANCE_OPTIONS : supportsAvatarStyles() ? STYLE_APPEARANCE_OPTIONS : LEGACY_APPEARANCE_OPTIONS;
  const appearanceColors = () => supportsAvatarWardrobe() ? APPEARANCE_COLORS : STYLE_APPEARANCE_COLORS;
  function canEdit(field) {
    if (selected === NEW) return data.capabilities?.create === true;
    const current = profile();
    return !!current && !current.archived && current.status !== 'archived' && data.capabilities?.edit === true && current.capabilities?.edit !== false && (field !== 'visible' || canSetVisibility()) && (field === undefined || profileAllowsField(current, field));
  }
  function draftFor(id) {
    if (!drafts.has(id)) {
      const original = data.profiles.find(item => item.id === id);
      const index = Math.max(0, data.profiles.indexOf(original));
      const fields = original ? {name: original.name || '', role: original.role || '', department: original.department || '', soul: original.soul || '', appearance: normalizeAgentAppearance(original.appearance, index), visible: original.visible !== false, integrations: copy(original.integrations || [])} : {
        name: '', role: data.default_creation_preset?.role || '', department: data.default_creation_preset?.department || '',
        soul: data.default_creation_preset?.soul || '', appearance: defaultAgentAppearance(data.profiles.length),
        visible: true, integrations: [],
      };
      drafts.set(id, {fields, base: copy(fields), revision: original?.revision, key: token(), touched: false});
    }
    return drafts.get(id);
  }
  const ownCatalog = () => (data.integration_catalog || []).filter(item => item.source_profile_id === selected);
  const canIntegrate = () => selected !== NEW && !!profile() && canEdit('integrations') && data.capabilities?.integrations === true && profile().capabilities?.integrations !== false;
  const dirty = draft => JSON.stringify(draft.fields) !== JSON.stringify(draft.base);
  // Assistant reads only editable profile data and authorized integration handles.
  // Return detached snapshots: neither opening the assistant nor reading its context mutates a draft.
  const handles = refs => (Array.isArray(refs) ? refs : []).map(ref => ({source_profile_id: ref.source_profile_id, server_name: ref.server_name}));
  function getAssistantContext() {
    if (disposed || loading || !selected) return null;
    const current = profile(), draft = selected && drafts.get(selected);
    const fields = draft?.fields;
    return copy({profile_id: selected, profile_name: fields?.name ?? current?.name ?? '', revision: (selected === NEW ? data.revision : current?.revision) ?? null,
      ...(Array.isArray(current?.editable_fields) ? {editable_fields: current.editable_fields.filter(field => field !== 'department')} : {}),
      fields: fields ? {name: fields.name, role: fields.role, soul: fields.soul, appearance: fields.appearance} : {},
      integrations: handles(fields?.integrations),
      integration_catalog: ownCatalog().map(item => ({source_profile_id: item.source_profile_id, server_name: item.server_name, label: item.label || item.server_name, importable: item.importable === true})),
      capabilities: {create: !disposed && !loading && data.capabilities?.create === true, edit: !disposed && !loading && selected !== NEW && canEdit(), integrations: !disposed && !loading && canIntegrate(), avatar_styles: supportsAvatarStyles(), avatar_wardrobe: supportsAvatarWardrobe()},
      dirty: !!draft && dirty(draft), tab});
  }
  let contextNotificationPending = false;
  function contextChanged() {
    if (disposed || contextNotificationPending || typeof onContextChange !== 'function') return;
    contextNotificationPending = true;
    queueMicrotask(() => {
      contextNotificationPending = false;
      if (!disposed) onContextChange(getAssistantContext());
    });
  }
  const proposalError = (code, message) => Object.assign(new Error(message), {code});
  const same = (a, b) => {
    const stable = value => Array.isArray(value) ? value.map(stable) : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(key => [key, stable(value[key])])) : value;
    return JSON.stringify(stable(a)) === JSON.stringify(stable(b));
  };
  function checkedAppearance(value, previous) {
    if (!value || typeof value !== 'object' || Array.isArray(value) || !Object.keys(value).length) throw proposalError('invalid_proposal', 'A aparência sugerida é inválida.');
    const enums = appearanceOptions(), colors = appearanceColors();
    for (const [key, item] of Object.entries(value)) {
      const validEnum = Object.hasOwn(enums, key) && (enums[key].includes(item) || key === 'gender' && APPEARANCE_GENDER_ALIASES.includes(item));
      const validColor = colors.includes(key) && typeof item === 'string' && /^#[0-9a-f]{6}$/i.test(item);
      if (!validEnum && !validColor) throw proposalError('invalid_proposal', 'A aparência sugerida contém um valor inválido.');
    }
    return normalizeAgentAppearance({...previous, ...value});
  }
  async function applyAssistantProposal(proposal, expectedContext) {
    if (disposed || busy || loading) throw proposalError('editor_busy', 'Aguarde o editor terminar a atualização.');
    const expected = expectedContext?.editor || expectedContext;
    if (!expected || !same(getAssistantContext(), expected)) throw proposalError('stale_context', 'O perfil ou o rascunho mudou. Peça uma nova sugestão antes de aplicar.');
    if (!selected || !canEdit()) throw proposalError('read_only', 'Seu acesso não permite esta alteração.');
    const draft = draftFor(selected);
    if (selected !== NEW && draft.revision !== profile()?.revision) throw proposalError('stale_context', 'Há uma versão mais recente deste perfil. Atualize os dados antes de aplicar.');
    const proposed = proposal?.values;
    if (!proposed || typeof proposed !== 'object' || Array.isArray(proposed) || !Object.keys(proposed).length) throw proposalError('invalid_proposal', 'A sugestão está incompleta.');
    const kind = proposal?.kind, changes = {};
    if (kind === 'profile_create' || kind === 'profile_update') {
      if ((kind === 'profile_create') !== (selected === NEW)) throw proposalError('wrong_profile', 'A sugestão pertence a outro tipo de perfil.');
      const {department, ...values} = proposed;
      const fields = Object.keys(IDENTITY_LIMITS);
      const allowed = kind === 'profile_create' ? fields : [...fields, 'appearance'];
      if (Object.keys(values).some(key => !allowed.includes(key)) || kind === 'profile_create' && fields.some(key => !(key in values))) throw proposalError('invalid_proposal', 'A sugestão contém campos inválidos.');
      if (Object.keys(values).some(key => !canEdit(key))) throw proposalError('read_only', 'A sugestão inclui campos indisponíveis para edição neste perfil.');
      for (const [key, value] of Object.entries(values)) {
        if (key === 'appearance') changes.appearance = checkedAppearance(value, draft.fields.appearance);
        else {
          if (typeof value !== 'string' || value.length > IDENTITY_LIMITS[key] || (key === 'soul' ? /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/ : /[\u0000-\u001f]/).test(value) || ['name','role'].includes(key) && !value.trim()) throw proposalError('invalid_proposal', 'Confira os campos da sugestão antes de aplicar.');
          changes[key] = key === 'soul' ? value : value.trim();
        }
      }
    } else if (kind === 'integrations_update') {
      if (selected === NEW || !canIntegrate()) throw proposalError('read_only', 'A configuração de integrações não está disponível para este perfil.');
      const values = proposed;
      if (Object.keys(values).length !== 1 || !Array.isArray(values.integrations) || values.integrations.length > 24) throw proposalError('invalid_proposal', 'A seleção de integrações é inválida.');
      changes.integrations = [];
      for (const ref of values.integrations) {
        if (!ref || typeof ref !== 'object' || Array.isArray(ref) || Object.keys(ref).length !== 2 || typeof ref.source_profile_id !== 'string' || typeof ref.server_name !== 'string' || !ref.source_profile_id || !ref.server_name) throw proposalError('invalid_proposal', 'Use somente integrações do catálogo autorizado.');
        const present = (profile().integrations || []).some(item => same(handles([item])[0], ref));
        const importable = ownCatalog().some(item => item.importable === true && same(handles([item])[0], ref));
        if (ref.source_profile_id !== selected || (!present && !importable) || changes.integrations.some(item => item.server_name === ref.server_name)) throw proposalError('invalid_proposal', 'A integração sugerida não está disponível no catálogo autorizado.');
        changes.integrations.push(copy(ref));
      }
    } else throw proposalError('invalid_proposal', 'Este tipo de sugestão não pode ser aplicado ao editor.');
    if (Object.entries(changes).every(([key, value]) => same(value, draft.base[key]))) throw proposalError('no_changes', 'Esta sugestão já está salva.');
    Object.assign(draft.fields, changes); draft.touched = true;
    renderMain();
    const outcome = await save({onlyFields: Object.keys(changes)});
    if (!outcome?.ok) throw outcome?.error || proposalError('save_failed', 'Não foi possível salvar. Seu rascunho está preservado.');
    return outcome;
  }
  function preview(appearance, index = 0, small = false, portrait = true) {
    const container = el('span', {class: small ? 'ae-avatar ae-avatar-small' : 'ae-avatar', 'aria-hidden': 'true'});
    if (portrait) {container.innerHTML = renderAgentPortrait(appearance,index); return container;}
    const Parser = doc.defaultView?.DOMParser;
    if (Parser) {
      const parsed = new Parser().parseFromString(renderAgentAppearancePreview(appearance, index), 'image/svg+xml');
      if (parsed.documentElement.tagName.toLowerCase() === 'svg') container.append(doc.importNode(parsed.documentElement, true));
    }
    return container;
  }
  const root = el('section', {class: 'ae-editor', 'aria-label': 'Configuração dos agentes'});
  const heading = el('header', {class: 'ae-page-heading'}, el('div', {}, el('p', {class: 'ae-eyebrow'}, 'SEU ESCRITÓRIO'), el('h1', {}, 'Agentes'), el('p', {class: 'ae-subtitle'}, 'Defina quem faz parte da equipe e como cada agente trabalha.')), button('Voltar ao escritório', () => onNavigate('office'), {class: 'ae-button ae-back'}));
  const layout = el('div', {class: 'ae-layout'}), sidebar = el('aside', {class: 'ae-sidebar', 'aria-label': 'Agentes da equipe'}), list = el('div', {class: 'ae-profile-list'}), main = el('div', {class: 'ae-main'});
  const guideHost = el('aside', {class: 'ae-guide-host', hidden: true, 'aria-label': 'Criar agente com Steve'});
  const search = el('input', {type: 'search', class: 'ae-search', placeholder: 'Buscar agente', 'aria-label': 'Buscar agente', autocomplete: 'off', oninput: event => {query = event.target.value; renderList();}});
  const create = button('+ Novo agente', () => choose(NEW), {class: 'ae-button ae-new', 'data-ae': 'new'});
  const sideFoot = el('div', {class: 'ae-team-tools'});
  const status = el('div', {class: 'ae-status', role: 'status', 'aria-live': 'polite'});
  sidebar.append(el('div', {class: 'ae-sidebar-head'}, el('h2', {}, 'Sua equipe'), search, create), list, sideFoot);
  layout.append(sidebar, main, guideHost); root.append(heading, status, layout); host.replaceChildren(root);

  function syncGuide() {
    const available = selected === NEW && typeof onGuideRequest === 'function' && data.profiles.some(item => item.id === 'default');
    const visible = available && guideOpen;
    guideHost.hidden = !visible;
    layout.classList.toggle('is-guided', visible);
    root.classList.toggle('has-guide', visible);
    if (visible && !guide) guide = mountAgentSetupGuide(guideHost, {
      request: onGuideRequest,
      steve: data.profiles.find(item => item.id === 'default'),
      getDraft: () => copy(draftFor(NEW).fields),
      readOnly: data.capabilities?.create !== true,
      onClose: () => {guideOpen = false; renderMain();},
      onApply: proposal => {
        if (disposed || selected !== NEW || busy || !canEdit()) return;
        const draft = draftFor(NEW);
        for (const [key, max] of Object.entries(IDENTITY_LIMITS)) {
          if (typeof proposal?.[key] !== 'string' || proposal[key].length > max) return;
        }
        for (const key of Object.keys(IDENTITY_LIMITS)) draft.fields[key] = proposal[key];
        draft.touched = true; tab = 'identity'; notice = 'Sugestão aplicada ao rascunho. Revise antes de criar o agente.';
        renderMain();
        main.querySelector('[name="name"]')?.focus({preventScroll: true});
        main.scrollIntoView?.({behavior: 'smooth', block: 'nearest'});
      }
    });
    if (available) guide?.setDraft?.(copy(draftFor(NEW).fields));
    guide?.setVisible?.(visible);
  }

  function renderList() {
    const matching = data.profiles.filter(item => `${item.name} ${item.role} ${item.department || ''}`.toLocaleLowerCase('pt-BR').includes(query.toLocaleLowerCase('pt-BR')));
    list.replaceChildren();
    for (const item of matching) {
      const itemButton = button('', () => choose(item.id), {class: `ae-profile${selected === item.id ? ' is-selected' : ''}`, 'data-profile-id': item.id, 'aria-current': selected === item.id ? 'page' : undefined});
      itemButton.append(preview(item.appearance, data.profiles.indexOf(item), true), el('span', {class: 'ae-profile-copy'}, el('strong', {}, item.name || 'Sem nome'), el('span', {}, item.role || 'Sem função')));
      if (item.visible === false) itemButton.append(el('span', {class: 'ae-hidden-dot', title: 'Fora do escritório', 'aria-label': 'Fora do escritório'}));
      list.append(itemButton);
    }
    if (!matching.length && !loadError) list.append(el('p', {class: 'ae-list-empty'}, loading ? 'Carregando equipe…' : query ? 'Nenhum agente encontrado.' : 'Sua equipe aparecerá aqui.'));
    create.disabled = busy || loading || data.capabilities?.create !== true;
    create.title = data.capabilities?.create === true ? '' : 'A criação de agentes não está disponível para este acesso.';
    renderTeamTools();
    void hydrateAgentPortraits(list);
  }
  function renderTeamTools() {
    sideFoot.replaceChildren();
    if (!data.profiles.length || data.capabilities?.visibility === false) return;
    const title = el('p', {class: 'ae-team-label'}, 'Composição do escritório');
    const restore = data.profiles.filter(item => item.visible !== false).length === 1 && data.profiles.some(item => item.id !== 'default' && item.visible === false) || data.team_mode === 'steve_only' || data.start_only_steve === true || data.can_restore_team === true || data.restore_available === true || data.team?.mode === 'steve_only';
    if (data.profiles.length === 1 && data.profiles[0].id === 'default' && !restore) return;
    const action = restore ? 'restore_team' : 'start_only_steve';
    const allowed = data.capabilities?.edit === true;
    const run = button(restore ? 'Restaurar equipe' : 'Começar só com Steve', () => {pendingTeam = true; renderTeamTools();}, {'data-ae': action, disabled: busy || !allowed});
    sideFoot.append(title, run, el('p', {}, restore ? 'Os agentes preservados voltam ao escritório.' : 'Os outros agentes saem da sala. Você pode restaurar a equipe depois.'));
    if (!allowed) sideFoot.append(el('p', {class: 'ae-help'}, 'Esta ação não está disponível para seu acesso.'));
    if (pendingTeam && allowed) sideFoot.append(el('div', {class: 'ae-team-confirm'}, el('p', {}, restore ? 'Restaurar a composição anterior?' : 'Deixar apenas Steve no escritório? Os perfis e históricos serão preservados.'), button(restore ? 'Confirmar restauração' : 'Confirmar', () => teamAction(action), {class: 'ae-button ae-button-primary', disabled: busy}), button('Cancelar', () => {pendingTeam = false; renderTeamTools();}, {disabled: busy})));
  }
  async function teamAction(action) {
    if (busy || data.capabilities?.edit !== true) return;
    pendingTeam = false;
    await perform(action, {revision: data.revision ?? data.team_revision ?? data.team?.revision, idempotency_key: token()}, action === 'restore_team' ? 'Equipe restaurada.' : 'O escritório agora começa com Steve. A equipe pode ser restaurada.');
  }
  function choose(id) {
    if (busy) return;
    selected = id; tab = 'identity'; notice = ''; draftFor(id); renderList(); renderMain();
    main.querySelector('h2')?.focus({preventScroll: true});
    if (id !== NEW) onProfileChange(id);
  }
  function updateStatus() {
    contextChanged();
    status.textContent = loadError || notice || (loading ? 'Atualizando agentes…' : '');
    status.classList.toggle('is-error', !!loadError);
    status.hidden = !status.textContent;
    const draft = selected && drafts.get(selected);
    const save = main.querySelector('[data-ae="save"]');
    if (save) {save.disabled = busy || !canEdit() || !draft || (!dirty(draft) && selected !== NEW); save.textContent = busy ? 'Salvando…' : selected === NEW ? 'Criar agente' : 'Salvar alterações';}
    const pending = main.querySelector('[data-ae="pending"]');
    if (pending) pending.textContent = draft && dirty(draft) ? 'Alterações não salvas' : selected === NEW ? 'Novo perfil' : 'Tudo salvo';
    const conflict = main.querySelector('[data-ae="conflict"]');
    if (conflict) conflict.hidden = !draft || !dirty(draft) || !profile() || profile().revision === draft.revision;
    const converse = main.querySelector('[data-ae="converse"]');
    if (converse) {converse.parentElement.hidden = !canConverse(); converse.disabled = busy || loading;}
    const chatStatus = main.querySelector('[data-ae="chat-status"]');
    if (chatStatus) {chatStatus.textContent = canConverse() ? '' : data.chat_unavailable || ''; chatStatus.hidden = !chatStatus.textContent;}
    for (const area of main.querySelectorAll('[data-open-area]')) area.disabled = busy || selected === NEW;
    for (const field of main.querySelectorAll('[data-edit-field]')) field.disabled = busy || !canEdit(field.dataset.editField);
    const restoreAppearance = main.querySelector('[data-ae="restore-appearance"]');
    if (restoreAppearance) restoreAppearance.disabled = busy || !canEdit('appearance') || !draft || JSON.stringify(draft.fields.appearance) === JSON.stringify(draft.base.appearance);
    for (const field of main.querySelectorAll('[name="integration"]')) { const item = data.integration_catalog?.find(item => item.server_name === field.dataset.integration && item.source_profile_id === field.dataset.source); field.disabled = busy || !canEdit() || !canIntegrate() || (!item?.importable && !field.checked); }
  }
  function renderMain() {
    contextChanged();
    avatarPreview?.destroy(); avatarPreview = null; pendingAppearanceMount = null;
    main.replaceChildren();
    syncGuide();
    if (!selected) {
      const title = loading ? 'Carregando seus agentes' : loadError ? 'Não foi possível carregar os agentes' : 'Escolha um agente';
      main.append(el('div', {class: 'ae-empty'}, el('h2', {}, title), loadError && onRetry ? button('Tentar novamente', onRetry, {'data-ae': 'retry'}) : null));
      updateStatus();
      return;
    }
    const draft = draftFor(selected), fields = draft.fields, isNew = selected === NEW;
    const summary = el('div', {class: 'ae-profile-heading'}, preview(fields.appearance, Math.max(0, data.profiles.findIndex(item => item.id === selected))), el('div', {}, el('p', {class: 'ae-eyebrow'}, isNew ? 'NOVA PESSOA NA EQUIPE' : 'PERFIL DO AGENTE'), el('h2', {tabindex: '-1', 'data-ae': 'title'}, fields.name || 'Novo agente'), el('p', {'data-ae': 'role'}, fields.role || 'Defina uma função para este agente')));
    const areas = typeof onOpenArea === 'function' ? el('nav', {class: 'ae-agent-areas', 'aria-label': 'Configurações deste agente'}) : null;
    const converse = typeof onConverse === 'function' && !isNew ? button('Conversar', () => {if (!busy && !loading && canConverse()) onConverse(selected);}, {class: 'ae-button ae-button-primary', 'data-ae': 'converse'}) : null;
    const profileActions = converse ? el('div', {class: 'ae-editor-chat', hidden: true}, converse) : null;
    if (areas) for (const [area, label] of [['intelligence', 'IA e modelo'], ['routines', 'Rotinas'], ['processes', 'Processos'], ['knowledge', 'Conhecimento']]) areas.append(button(label, () => {if (!busy && selected !== NEW) onOpenArea(area, selected);}, {class: 'ae-button ae-area-button', 'data-open-area': area, disabled: busy || isNew, 'aria-label': `${label} de ${fields.name || 'novo agente'}`}));
    const tabs = el('div', {class: 'ae-tabs', role: 'tablist', 'aria-label': 'Configurações do agente'});
    for (const [id, label] of TABS) tabs.append(button(label, () => changeTab(id), {class: 'ae-tab', id: `ae-tab-${id}`, role: 'tab', 'aria-selected': tab === id ? 'true' : 'false', tabindex: tab === id ? '0' : '-1', 'aria-controls': 'ae-tab-panel', 'data-tab': id}));
    tabs.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault(); const index = TABS.findIndex(([id]) => id === tab);
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? TABS.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + TABS.length) % TABS.length;
      changeTab(TABS[next][0]); main.querySelector(`[data-tab="${tab}"]`)?.focus();
    });
    const panel = el('div', {class: 'ae-tab-panel', id: 'ae-tab-panel', role: 'tabpanel', 'aria-labelledby': `ae-tab-${tab}`});
    if (tab === 'identity') renderIdentity(panel, draft, isNew);
    else if (tab === 'appearance') renderAppearance(panel, draft);
    else renderIntegrations(panel, draft, isNew);
    const conflict = el('div', {class: 'ae-conflict', 'data-ae': 'conflict', hidden: true}, el('p', {}, 'Há uma versão mais recente deste agente. Seu rascunho continua aqui.'), button('Carregar versão salva', () => {drafts.delete(selected); notice = ''; renderMain();}, {disabled: busy}));
    const footer = el('footer', {class: 'ae-footer'}, el('span', {'data-ae': 'pending', class: 'ae-save-state'}), el('div', {class: 'ae-footer-actions'}, button('Descartar alterações', () => {drafts.delete(selected); notice = ''; renderMain();}, {'data-ae': 'discard', disabled: busy || !dirty(draft)}), button(isNew ? 'Criar agente' : 'Salvar alterações', save, {class: 'ae-button ae-button-primary', 'data-ae': 'save'})));
    main.append(summary);
    if (profileActions) main.append(profileActions, el('p', {class: 'ae-note ae-editor-chat', 'data-ae': 'chat-status', hidden: true}));
    if (isNew && typeof onGuideRequest === 'function' && data.profiles.some(item => item.id === 'default')) main.append(el('div', {class: 'ae-creation-tools'}, button(guideOpen ? 'Preencher sem ajuda' : 'Pedir ajuda ao Steve', () => {guideOpen = !guideOpen; renderMain();}, {'data-ae': 'toggle-guide', 'aria-expanded': guideOpen ? 'true' : 'false'}), button('Voltar à equipe', () => choose(data.profiles[0]?.id), {'data-ae': 'back-team'})));
    if (areas) main.append(areas);
    main.append(tabs, conflict, panel);
    main.append(footer);
    if (!canEdit()) main.append(el('p', {class: 'ae-read-only'}, 'Seu acesso permite consultar este perfil. A edição não está disponível.'));
    updateStatus();
    pendingAppearanceMount?.(); pendingAppearanceMount = null;
    void hydrateAgentPortraits(main);
  }
  function changeTab(id) {tab = id; renderMain();}
  function field(label, name, value, description, options = {}) {
    const id = `ae-field-${name}`;
    const control = el(options.multiline ? 'textarea' : 'input', {id, name, 'data-edit-field': name, maxlength: options.maxlength || (options.multiline ? 12000 : 160), ...(options.multiline ? {rows: 10} : {type: 'text'}), ...(description ? {'aria-describedby': `${id}-help`} : {}), ...options.attrs});
    control.value = value;
    control.addEventListener('input', () => {
      if (busy || !canEdit(name)) return;
      const draft = draftFor(selected); draft.fields[name] = control.value; draft.touched = true;
      if (name === 'name') main.querySelector('[data-ae="title"]').textContent = control.value || 'Novo agente';
      if (name === 'role') main.querySelector('[data-ae="role"]').textContent = control.value || 'Defina uma função para este agente';
      if (selected === NEW) guide?.setDraft?.(copy(draft.fields));
      updateStatus(); const discard = main.querySelector('[data-ae="discard"]'); if (discard) discard.disabled = busy || !dirty(draft);
    });
    return el('div', {class: 'ae-field'}, el('label', {for: id}, label), control, description ? el('p', {class: 'ae-help', id: `${id}-help`}, description) : null);
  }
  function renderIdentity(panel, draft, isNew) {
    const soulMarker = profile()?.required_soul_marker;
    const soulHelp = 'Descreva responsabilidades, critérios de qualidade, limites e forma de responder. As alterações valem para novas sessões.'
      + (soulMarker ? ` Mantenha “${soulMarker}” nas instruções.` : '');
    panel.append(el('div', {class: 'ae-section-intro'}, el('h3', {}, 'Identidade e jeito de trabalhar'), el('p', {}, 'Dê uma direção clara para este agente. Estas instruções acompanham o perfil.')), el('div', {class: 'ae-field-grid'}, field('Nome', 'name', draft.fields.name, '', {maxlength: 120, attrs: {required: true, autocomplete: 'off', placeholder: 'Como o agente se chama?'}}), field('Função', 'role', draft.fields.role, '', {maxlength: 180, attrs: {required: true, placeholder: 'Ex.: Designer de produto'}})), field('Instruções · SOUL', 'soul', draft.fields.soul, soulHelp, {multiline: true, attrs: {spellcheck: 'true', placeholder: 'Qual é a missão deste agente? Como ele deve trabalhar?'}}));
    if (isNew) panel.querySelector('[name="soul"]')?.setAttribute('rows', '6');
    if (isNew) panel.append(el('p', {class: 'ae-note'}, 'O novo agente começa com este perfil e sem conversas ou tarefas anteriores.'));
    else if (canSetVisibility()) {
      const toggle = el('input', {type: 'checkbox', 'data-edit-field': selected !== 'default' ? 'visible' : undefined, disabled: selected === 'default', name: 'visible'}); toggle.checked = draft.fields.visible;
      toggle.addEventListener('change', () => {if (selected === 'default' || busy || !canEdit('visible')) {toggle.checked = draft.fields.visible; return;} draft.fields.visible = toggle.checked; updateStatus(); main.querySelector('[data-ae="discard"]').disabled = busy || !dirty(draft);});
      panel.append(el('label', {class: 'ae-visibility'}, toggle, el('span', {}, el('strong', {}, 'Presente no escritório'), el('span', {}, selected === 'default' ? 'Steve permanece no escritório como agente principal.' : 'Controle quem aparece na sala. O perfil e o histórico são preservados.'))));
    }
  }
  function renderAppearance(panel, draft) {
    const fields = draft.fields, index = Math.max(0, data.profiles.findIndex(item => item.id === selected));
    const expanded = supportsAvatarStyles(), fullWardrobe = supportsAvatarWardrobe(), options = appearanceOptions();
    const defaults = defaultAgentAppearance(index);
    const stage = el('div', {class: 'ae-character-stage', 'aria-label': 'Prévia do personagem em 3D', 'data-ae': 'character-preview'});
    const stageMessage = el('p', {class: 'ae-character-caption'}, 'Arraste para girar');
    const views = el('div', {class: 'ae-view-controls', role: 'group', 'aria-label': 'Ângulo da prévia'}, ...[['front', 'Frente'], ['back', 'Costas'], ['detail', 'Detalhe'], ['reset', 'Restaurar vista']].map(([view, label]) => button(label, () => view === 'reset' ? avatarPreview?.resetView() : avatarPreview?.setView(view), {'data-view': view, class: 'ae-button ae-view-button'})));
    const stageActions = el('div', {class: 'ae-character-actions'},
      button('↻ Randomizar', () => applyAppearance(randomAgentAppearance(fields.appearance, Math.random, {legacy: !expanded, wardrobe: fullWardrobe, gender: fields.appearance.gender})), {'data-ae': 'randomize', 'data-edit-field': 'appearance', class: 'ae-button ae-randomize'}),
      button('Restaurar aparência', () => applyAppearance(draft.base.appearance), {'data-ae': 'restore-appearance', 'data-edit-field': 'appearance', class: 'ae-button ae-restore-appearance'}));
    const stageColumn = el('div', {class: 'ae-character-column'}, el('div', {class: 'ae-character-frame'}, stage, stageMessage, views), stageActions);
    const wardrobe = el('div', {class: 'ae-wardrobe'}), paletteSlots = [], choiceSlots = [];
    const categoryControls = el('div', {class: 'ae-category-controls', role: 'group', 'aria-label': 'Categorias de aparência'});
    const categories = {};
    const selectCategory = category => {appearanceCategory = category; for (const [key, content] of Object.entries(categories)) content.hidden = key !== category; for (const control of categoryControls.children) control.setAttribute('aria-pressed', String(control.dataset.category === category));};
    const categoryLabels = [['outfit', 'Roupa'], ['hair', 'Cabelo'], ['face', 'Rosto']];
    if (expanded) categoryLabels.push(['accessories', 'Acessórios']);
    if (fullWardrobe) categoryLabels.splice(1, 0, ['bottom', 'Calças e calçados']);
    for (const [key, label] of categoryLabels) {
      categoryControls.append(button(label, () => selectCategory(key), {class: 'ae-category', 'data-category': key, 'aria-controls': `ae-category-${key}`}));
      categories[key] = el('div', {class: 'ae-category-content', id: `ae-category-${key}`});
    }
    const syncCurrentColors = () => {
      for (const {key, label, colors, swatches} of paletteSlots) {
        const value = fields.appearance[key], old = swatches.querySelector('[data-current-color]');
        if (!/^#[0-9a-f]{6}$/i.test(value) || colors.includes(value)) {old?.remove(); continue;}
        let current = old;
        if (!current) {
          current = button('', () => chooseAppearance(key, current.dataset.appearanceValue), {class: 'ae-swatch', 'data-edit-field': 'appearance', 'data-appearance-key': key, 'data-current-color': true});
          swatches.append(current);
        }
        current.dataset.appearanceValue = value;
        current.setAttribute('aria-label', `${label}: cor atual`); current.title = 'Cor atual'; current.setAttribute('aria-pressed', 'true'); current.style.setProperty('--ae-swatch', value);
      }
    };
    const refreshAppearance = () => {
      syncChoiceGroups();
      syncPresets();
      syncCurrentColors();
      avatarPreview?.update(fields.appearance);
      main.querySelector('.ae-profile-heading .ae-avatar')?.replaceWith(preview(fields.appearance, index));
      void hydrateAgentPortraits(main.querySelector('.ae-profile-heading'));
      for (const choice of wardrobe.querySelectorAll('[data-appearance-key]')) {
        const key = choice.dataset.appearanceKey, value = choice.dataset.appearanceValue;
        choice.setAttribute('aria-pressed', fields.appearance[key] === value ? 'true' : 'false');
        const thumb = choice.querySelector('.ae-avatar');
        if (thumb) thumb.replaceWith(choicePreview(key, value));
      }
      for (const input of wardrobe.querySelectorAll('input[type="color"]')) input.value = fields.appearance[input.name];
      if (selected === NEW) guide?.setDraft?.(copy(draft.fields));
      updateStatus(); const discard = main.querySelector('[data-ae="discard"]'); if (discard) discard.disabled = busy || !dirty(draft);
    };
    const applyAppearance = changes => {
      if (busy || !canEdit('appearance')) return;
      fields.appearance = {...fields.appearance, ...changes};
      refreshAppearance();
    };
    const choiceChanges = (key, value) => {
      const changes = {[key]: value};
      if (key === 'gender' && value !== fields.appearance.gender) {
        for (const field of ['outfit', 'beard', 'makeup']) {
          if (!wardrobeChoices(field, value).includes(fields.appearance[field])) changes[field] = defaults[field];
        }
      }
      return changes;
    };
    const chooseAppearance = (key, value) => applyAppearance(choiceChanges(key, value));
    const choicePreview = (key, value) => {
      const visual = preview({
        ...fields.appearance,
        ...choiceChanges(key, value),
        ...(key === 'hairstyle' ? {headwear: 'none'} : {}),
        ...(key === 'makeup' || key === 'jewelry' ? {accessory: 'none'} : {}),
      }, index, false, false);
      const box = {gender: '14 16 52 62', outfit: '15 43 50 42', hairstyle: '16 6 48 56', headwear: '17 10 46 44', makeup: '26 25 28 26', jewelry: '19 30 42 35', sleeves: '14 47 52 37', arm_accessory: '14 51 52 33', bottom: '22 69 36 26', footwear: '22 83 36 13'};
      visual.querySelector('svg')?.setAttribute('viewBox', box[key] || '20 18 40 38');
      return visual;
    };
    const choiceButton = (key, value) => {
      const label = APPEARANCE_LABELS[key][value];
      const choice = button('', () => chooseAppearance(key, value), {class: 'ae-wardrobe-choice', 'data-edit-field': 'appearance', 'data-appearance-key': key, 'data-appearance-value': value, 'aria-pressed': fields.appearance[key] === value ? 'true' : 'false', 'aria-label': label});
      choice.append(choicePreview(key, value), el('span', {}, label));
      return choice;
    };
    const group = (title, description = '') => el('fieldset', {class: 'ae-wardrobe-group'}, el('legend', {}, title), description ? el('p', {class: 'ae-help'}, description) : null);
    const choiceGroup = (key, title, className, description) => {
      const fieldset = group(title, description), list = el('div', {class: className});
      fieldset.append(list);
      choiceSlots.push({key, fieldset, list});
      return fieldset;
    };
    const syncChoiceGroups = () => {
      for (const {key, fieldset, list} of choiceSlots) {
        const current = fields.appearance[key];
        const contextual = expanded && ['outfit', 'makeup', 'beard'].includes(key);
        const allowed = contextual ? wardrobeChoices(key, fields.appearance.gender) : options[key];
        const choices = options[key].filter(value => allowed.includes(value) || value === current);
        fieldset.hidden = contextual && (key === 'makeup' || key === 'beard') && choices.length === 1;
        if (fieldset.hidden) {if (list.firstChild) list.replaceChildren(); continue;}
        const previous = [...list.children];
        if (choices.length === previous.length && choices.every((value, i) => value === previous[i].dataset.appearanceValue)) continue;
        const focused = doc.activeElement;
        list.replaceChildren(...choices.map(value => previous.find(choice => choice.dataset.appearanceValue === value) || choiceButton(key, value)));
        if (list.contains(focused)) focused.focus({preventScroll: true});
      }
    };
    const quickStyles = group('Looks prontos'), presetList = el('div', {class: 'ae-preset-choices'});
    quickStyles.append(presetList);
    const presetChanges = preset => ({
      headwear: 'none', beard: 'none', accessory: 'none', makeup: 'none', jewelry: 'none',
      ...(fullWardrobe ? {sleeves: defaults.sleeves, arm_accessory: defaults.arm_accessory, bottom: defaults.bottom, footwear: defaults.footwear, shoe_color: defaults.shoe_color} : {}),
      ...preset,
    });
    const matchesPreset = preset => Object.entries(presetChanges(preset)).every(([key, value]) => fields.appearance[key] === value);
    let presetGender;
    const syncPresets = () => {
      if (!expanded) return;
      const gender = fields.appearance.gender;
      const presets = fullWardrobe ? WARDROBE_PRESETS[gender] : gender === 'feminine' ? FEMININE_PRESETS : {};
      quickStyles.hidden = !Object.keys(presets).length;
      if (presetGender !== gender) {
        presetGender = gender;
        presetList.replaceChildren(...Object.entries(presets).map(([label, preset]) => button(label, () => applyAppearance(presetChanges(preset)), {
          'data-appearance-preset': label, 'data-edit-field': 'appearance', class: 'ae-button ae-preset',
        })));
      }
      for (const control of presetList.children) control.setAttribute('aria-pressed', String(matchesPreset(presets[control.dataset.appearancePreset])));
    };
    if (expanded) wardrobe.append(el('div', {class: 'ae-avatar-style'}, choiceGroup('gender', 'Gênero do avatar', 'ae-gender-cards'), quickStyles));
    wardrobe.append(categoryControls, ...Object.values(categories));
    categories.outfit.append(choiceGroup('outfit', 'Estilo de roupa', 'ae-outfit-cards'));
    if (fullWardrobe) {
      categories.outfit.append(choiceGroup('sleeves', 'Mangas', 'ae-detail-choices'));
      categories.bottom.append(choiceGroup('bottom', 'Parte de baixo', 'ae-detail-choices'), choiceGroup('footwear', 'Calçados', 'ae-detail-choices'));
      categories.accessories.append(choiceGroup('arm_accessory', 'Braços e pulsos', 'ae-detail-choices'));
    }
    const palettes = [
      ['shirt', 'Cor da roupa', 'outfit', ['#4e8d88','#6e8cac','#a080a8','#c08b57','#859867','#b77d77','#343b43','#e5dfd1']],
      ['pants', expanded ? 'Cor da parte de baixo' : 'Cor da calça', fullWardrobe ? 'bottom' : 'outfit', ['#343b43','#565959','#566b80','#726458','#979386','#c3b9a5','#3f4d48','#ebe6da']],
      ['skin', 'Tom de pele', 'face', ['#f2d2b6','#e0b899','#d5a17d','#bd8d72','#a77658','#875b43','#654332','#412c25']],
      ['hair', 'Cor do cabelo', 'hair', ['#242321','#403b34','#5d4838','#79604b','#a77747','#d4b67e','#a4a39e','#e0ddd5']],
    ];
    if (fullWardrobe) palettes.push(['shoe_color', 'Cor dos calçados', 'bottom', ['#454744','#ebe6da','#141a20','#795641','#7b85a9','#946259']]);
    for (const [key, label, category, colors] of palettes) {
      const colorGroup = group(label), swatches = el('div', {class: 'ae-swatches', role: 'group', 'aria-label': label});
      for (const [i, color] of colors.entries()) {
        const swatch = button('', () => chooseAppearance(key, color), {class: 'ae-swatch', 'data-edit-field': 'appearance', 'data-appearance-key': key, 'data-appearance-value': color, 'aria-pressed': fields.appearance[key] === color ? 'true' : 'false', 'aria-label': `${label}: opção ${i + 1}`, title: color});
        swatch.style.setProperty('--ae-swatch', color); swatches.append(swatch);
      }
      paletteSlots.push({key, label, colors, swatches});
      colorGroup.append(swatches); categories[category].append(colorGroup);
    }
    syncCurrentColors();
    categories.hair.prepend(choiceGroup('hairstyle', 'Cortes e penteados', 'ae-detail-choices'));
    (categories.accessories || categories.hair).append(choiceGroup('headwear', 'Chapéu', 'ae-detail-choices', 'Boné e gorro usam a cor da roupa.'));
    (categories.accessories || categories.face).append(choiceGroup('accessory', expanded ? 'Óculos e fones' : 'Acessórios', 'ae-detail-choices'));
    if (expanded) {
      categories.accessories.prepend(choiceGroup('jewelry', 'Joias', 'ae-detail-choices'));
      categories.face.append(choiceGroup('makeup', 'Maquiagem', 'ae-detail-choices'));
    }
    categories.face.append(choiceGroup('beard', 'Barba', 'ae-detail-choices', 'A barba usa a cor do cabelo.'));
    for (const [key, label, category] of palettes) {
      const input = el('input', {type: 'color', value: fields.appearance[key], 'aria-label': label, 'data-edit-field': 'appearance', name: key});
      input.addEventListener('input', () => chooseAppearance(key, input.value));
      const custom = el('label', {class: 'ae-color-field ae-custom-color'}, el('span', {}, `Personalizar · ${label}`), input);
      categories[category].append(custom);
    }
    syncChoiceGroups();
    syncPresets();
    selectCategory(Object.hasOwn(categories, appearanceCategory) ? appearanceCategory : 'outfit');
    panel.append(el('div', {class: 'ae-character-editor'}, stageColumn, wardrobe));
    pendingAppearanceMount = () => {avatarPreview = mountAgentAvatarPreview(stage, fields.appearance, index);};
  }
  function renderIntegrations(panel, draft, isNew) {
    panel.append(el('div', {class: 'ae-section-intro'}, el('h3', {}, 'Ferramentas deste agente'), el('p', {}, 'Escolha quais configurações este perfil pode usar. As alterações valem para novas sessões.')));
    if (isNew) {panel.append(el('div', {class: 'ae-note'}, 'O agente já nasce com memória, habilidades, lista de tarefas, pesquisa na web e leitura de imagens. Crie-o para consultar as integrações.')); return;}
    const current = profile();
    const statusLabel = {pending: 'A verificar', legacy: 'Configuração anterior', unavailable: 'Indisponível'}[current?.integration_status] || 'A verificar';
    panel.append(el('div', {class: 'ae-integration-card'}, el('div', {}, el('h4', {}, 'Configuração individual'), el('p', {}, draft.fields.integrations.length ? `${draft.fields.integrations.length} integração(ões) selecionada(s) para este agente.` : 'Nenhuma integração selecionada para este agente.')), el('span', {class: 'ae-integration-status'}, statusLabel)));
    panel.append(el('p', {class: 'ae-help'}, 'Uma configuração salva não comprova uma conexão ativa. A disponibilidade é confirmada pelo serviço.'));
    if (current?.integration_status === 'legacy') panel.append(el('p', {class: 'ae-note'}, 'Este perfil usa uma configuração anterior. Salvar uma seleção aplica uma configuração individual às próximas sessões.'));
    const verification = current?.verification;
    if (verification) panel.append(el('p', {class: 'ae-help'}, `${verification.builtin_policy === 'verified' ? 'Política de ferramentas internas verificada.' : 'Política de ferramentas internas com verificação pendente.'} ${verification.mcp_connections === 'not_verified' ? 'As conexões externas ainda não foram verificadas.' : ''}`));
    const catalog = ownCatalog();
    if (!catalog.length && !draft.fields.integrations.length) {
      panel.append(el('p', {class: 'ae-note'}, 'Conecte uma conta na página Integrações deste agente.'));
      return;
    }
    panel.append(el('p', {class: 'ae-integration-label'}, 'Conexões deste agente'));
    const sources = el('div', {class: 'ae-integration-sources'});
    const items = [...catalog];
    for (const ref of draft.fields.integrations) if (!items.some(item => item.source_profile_id === ref.source_profile_id && item.server_name === ref.server_name)) items.push({...ref, label: ref.server_name, importable: false, reason: 'A origem desta configuração não está disponível no catálogo atual.'});
    for (const item of items) {
      const selectedRef = () => draft.fields.integrations.some(ref => ref.source_profile_id === item.source_profile_id && ref.server_name === item.server_name);
      const allowed = canIntegrate() && item.importable === true;
      const input = el('input', {type: 'checkbox', name: 'integration', 'data-integration': item.server_name, 'data-source': item.source_profile_id, 'aria-label': item.label || item.server_name});
      input.checked = selectedRef(); input.disabled = busy || !canEdit() || (!allowed && !input.checked);
      input.addEventListener('change', () => {
        if (busy || !canEdit() || !canIntegrate()) {input.checked = selectedRef(); return;}
        if (input.checked && !allowed) {input.checked = false; return;}
        draft.fields.integrations = draft.fields.integrations.filter(ref => !(ref.source_profile_id === item.source_profile_id && ref.server_name === item.server_name));
        if (input.checked) draft.fields.integrations.push({source_profile_id: item.source_profile_id, server_name: item.server_name});
        updateStatus(); main.querySelector('[data-ae="discard"]').disabled = busy || !dirty(draft);
        const summary = main.querySelector('.ae-integration-card p'); if (summary) summary.textContent = draft.fields.integrations.length ? `${draft.fields.integrations.length} integração(ões) selecionada(s) para este agente.` : 'Nenhuma integração selecionada para este agente.';
      });
      const source = data.profiles.find(p => p.id === item.source_profile_id);
      sources.append(el('label', {class: `ae-integration-source${allowed ? '' : ' is-disabled'}`}, input, el('span', {}, el('strong', {}, item.label || item.server_name), el('small', {}, `Origem: ${source?.name || item.source_profile_id} · ${item.server_name}`), !allowed ? el('small', {}, item.reason || 'A importação desta configuração está indisponível para seu acesso.') : null)));
    }
    panel.append(sources, el('p', {class: 'ae-help'}, 'Cada conexão pertence a este agente nesta organização.'));
    if (!canIntegrate()) panel.append(el('p', {class: 'ae-note'}, 'A configuração de integrações por agente não está disponível para seu acesso.'));
  }
  async function save(options = {}) {
    if (busy || loading || !canEdit()) return {ok: false, error: proposalError('read_only', 'A edição não está disponível.')};
    const id = selected, draft = draftFor(id), fields = copy(draft.fields);
    if (fields.soul.length > 12000 && (id === NEW || fields.soul !== draft.base.soul)) {notice = 'As instruções SOUL aceitam até 12.000 caracteres.'; updateStatus(); main.querySelector('[name="soul"]')?.focus(); return {ok: false, error: proposalError('invalid_change', notice)};}
    const missingIdentity = ['name', 'role'].find(key => canEdit(key) && !fields[key].trim());
    if (missingIdentity) {notice = 'Preencha o nome e a função para continuar.'; updateStatus(); main.querySelector(`[name="${missingIdentity}"]`)?.focus(); return {ok: false, error: proposalError('invalid_change', notice)};}
    for (const key of ['name', 'role']) if (canEdit(key)) fields[key] = fields[key].trim();
    const isNew = id === NEW;
    if (!isNew && !dirty(draft)) return {ok: false, error: proposalError('no_changes', 'Não há alterações para salvar.')};
    const changes = {};
    for (const key of options.onlyFields || Object.keys(fields)) if (JSON.stringify(fields[key]) !== JSON.stringify(draft.base[key])) changes[key] = fields[key];
    if (Object.keys(changes).some(key => !canEdit(key))) {
      notice = 'O rascunho inclui campos indisponíveis para edição. Descarte as alterações para continuar.';
      updateStatus();
      return {ok: false, error: proposalError('read_only', notice)};
    }
    let appearance = fields.appearance;
    if ((isNew || changes.appearance) && !supportsAvatarWardrobe()) {
      const enums = appearanceOptions(), colors = appearanceColors(), keys = [...colors, ...Object.keys(enums)];
      const defaults = defaultAgentAppearance();
      const needsNewStyles = Object.keys(APPEARANCE_OPTIONS).some(key =>
        Object.hasOwn(enums, key) ? !enums[key].includes(appearance[key]) : appearance[key] !== defaults[key]);
      const needsNewColors = APPEARANCE_COLORS.some(key => !colors.includes(key) && appearance[key] !== defaults[key]);
      if (needsNewStyles || needsNewColors) {
        notice = 'Os novos estilos de avatar estão indisponíveis neste momento. Seu rascunho está preservado.';
        updateStatus();
        return {ok: false, error: proposalError('invalid_change', notice)};
      }
      appearance = Object.fromEntries(keys.map(key => [key, appearance[key]]));
      if (changes.appearance) changes.appearance = appearance;
    }
    const payload = isNew ? {revision: data.revision, idempotency_key: draft.key, name: fields.name, role: fields.role, soul: fields.soul, appearance, integrations: fields.integrations} : {profile_id: id, revision: draft.revision, idempotency_key: draft.key, changes};
    const signature = JSON.stringify({...payload, idempotency_key: undefined});
    if (draft.requestSignature && draft.requestSignature !== signature) {draft.key = token(); payload.idempotency_key = draft.key;}
    draft.requestSignature = signature;
    return perform(isNew ? 'create' : 'save', payload, isNew ? 'Agente criado.' : 'Alterações salvas.', result => {
      if (!isNew && options.onlyFields) {
        const saved = data.profiles.find(item => item.id === id);
        const remainder = Object.fromEntries(Object.entries(draft.fields).filter(([key]) => !options.onlyFields.includes(key) && !same(draft.fields[key], draft.base[key])));
        drafts.delete(id);
        const nextDraft = draftFor(id);
        Object.assign(nextDraft.fields, remainder);
        nextDraft.revision = saved?.revision;
      } else drafts.delete(id);
      if (isNew) {
        const newId = result?.profile?.id || result?.profile_id || result?.created_profile_id || data.profiles.find(item => !beforeIds.has(item.id))?.id;
        if (newId) selected = newId;
      }
    }, !!options.onlyFields || !isNew && Object.hasOwn(profile(), 'editable_fields'));
  }
  let beforeIds = new Set();
  async function perform(action, payload, success, after, confirmSaved = false) {
    if (busy || disposed) return {ok: false, error: proposalError('editor_busy', 'O editor está ocupado.')};
    busy = true; notice = ''; loadError = ''; beforeIds = new Set(data.profiles.map(item => item.id)); updateStatus(); renderList();
    try {
      if (typeof onAction !== 'function') throw new Error('Action unavailable');
      const result = await onAction(action, payload);
      if (disposed) return {ok: false, error: proposalError('editor_closed', 'O editor foi fechado.')};
      if (!result || result.ok === false || result.error) throw proposalError('save_failed', 'Não foi possível confirmar a alteração.');
      if (['save','create'].includes(action) && !Array.isArray(result.profiles)) throw proposalError('save_failed', 'Não foi possível confirmar o perfil salvo.');
      if (['save','create'].includes(action)) {
        const saved = action === 'save' ? result.profiles.find(item => item.id === payload.profile_id) : result.profiles.find(item => result.created_profile_id ? item.id === result.created_profile_id : !beforeIds.has(item.id));
        if (!saved || saved.revision == null) throw proposalError('save_failed', 'Não foi possível confirmar o perfil salvo.');
        if (confirmSaved) {
          const requested = action === 'save' ? payload.changes : Object.fromEntries(['name','role','soul','appearance','integrations'].map(key => [key, payload[key]]));
          const comparable = (key, value) => key === 'integrations' ? handles(value).sort((a, b) => a.server_name.localeCompare(b.server_name) || a.source_profile_id.localeCompare(b.source_profile_id)) : value;
          if (Object.entries(requested).some(([key, value]) => {
            const actual = key === 'appearance' && saved.appearance
              ? Object.fromEntries(Object.keys(value).map(field => [field, saved.appearance[field]]))
              : saved[key];
            return !same(comparable(key, value), comparable(key, actual));
          })) throw proposalError('save_failed', 'A resposta não confirmou os valores salvos. Seu rascunho está preservado.');
        }
      }
      if (result?.profiles) data = {...data, ...result, profiles: result.profiles};
      after?.(result); notice = success; onSaved(result, {action, profile_id: selected});
      if (['save', 'create'].includes(action) && selected !== NEW) onProfileChange(selected);
      return {ok: true, action, profile_id: selected, result};
    } catch (error) {
      if (!disposed) loadError = error?.code === 'profile_soul_identity_required' ? 'Mantenha o nome indicado nas instruções SOUL. Seu rascunho está preservado.' : errorText(error);
      return {ok: false, error};
    }
    finally {if (!disposed) {busy = false; renderList(); renderMain();}}
  }
  function update(next, options = {}) {
    if (disposed) return;
    const oldProfile = profile(), oldSelected = selected, oldAppearanceOptions = appearanceOptions();
    if (next && Array.isArray(next.profiles)) data = {...data, ...next, profiles: next.profiles};
    loading = options.loading === true; loadError = options.error ? (typeof options.error === 'string' ? options.error : errorText(options.error)) : '';
    if (!selected || selected !== NEW && !data.profiles.some(item => item.id === selected)) selected = data.profiles.find(item => item.id === selectedProfile)?.id || data.profiles[0]?.id || null;
    const draft = selected && drafts.get(selected);
    const active = doc.activeElement;
    const editing = main.contains(active) && /^(INPUT|TEXTAREA|SELECT)$/.test(active?.tagName || '');
    if (draft && !dirty(draft) && !editing && oldProfile?.revision !== profile()?.revision) drafts.delete(selected);
    renderList();
    if (!main.firstChild || oldSelected !== selected || !draft || tab === 'appearance' && oldAppearanceOptions !== appearanceOptions() || !dirty(draft) && !editing && oldProfile?.revision !== profile()?.revision) renderMain();
    else updateStatus();
  }
  renderList(); renderMain();
  return {update, getAssistantContext, applyAssistantProposal, destroy() {disposed = true; guide?.destroy(); guide = null; avatarPreview?.destroy(); avatarPreview = null; pendingAppearanceMount = null; drafts.clear(); host.replaceChildren();}};
}
