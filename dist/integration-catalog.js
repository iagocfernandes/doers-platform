import {escapeHTML as esc} from './ui.js';
import {renderIntegrationBrand} from './integration-brand.js';

const categories = {
  all: 'Todas as áreas',
  collaboration: 'Colaboração',
  productivity: 'Produtividade',
  crm: 'CRM e vendas',
  marketing: 'Marketing',
  finance: 'Finanças',
  support: 'Atendimento',
  ecommerce: 'Comércio eletrônico',
  hr: 'Recursos humanos',
  'developer-tools': 'Desenvolvimento',
  analytics: 'Dados e análise',
  design: 'Design',
  scheduling: 'Agenda',
  documents: 'Documentos',
  ai: 'Inteligência artificial',
};
const authTypes = {all: 'Todos os métodos', oauth: 'OAuth', api_key: 'Chave de API'};
const oauthSchemes = ['OAUTH1', 'OAUTH2', 'DCR_OAUTH'];
const setupMessage = 'A Doers precisa ativar a autorização de contas para este espaço.';
const validItem = item => typeof item?.id === 'string' &&
  /^[a-z0-9_][a-z0-9_-]{0,63}$/.test(item.id) && !['whatsapp', 'catalog'].includes(item.id) &&
  item?.kind === 'composio' && typeof item.name === 'string' && item.name.trim();
const values = value => Array.isArray(value) ? value : [];
const options = labels => Object.entries(labels).map(([value, label]) =>
  `<option value="${value}">${label}</option>`).join('');

function authMethods(item) {
  const schemes = [...values(item.auth_schemes), ...values(item.managed_auth_schemes)];
  const methods = [];
  if (schemes.some(scheme => oauthSchemes.includes(scheme))) methods.push('oauth');
  if (schemes.includes('API_KEY')) methods.push('api_key');
  return methods;
}

export function mountIntegrationCatalog(root, {
  api, url, organizationId, agentId, profileId, getRows, canWrite, hasAdvanced,
  onConnect, onViewConnection, onHelp, onAdvanced, onSessionExpired = () => {}, selectedToolkit = null,
}) {
  const body = root.querySelector('[data-catalog-body]');
  if (!body || !organizationId || !agentId || !profileId) throw new Error('Catalog identity required');

  body.innerHTML = `
    <div class="integration-catalog-controls">
      <label class="integration-catalog-search">Buscar ferramenta
        <input type="search" data-search placeholder="Ex.: Trello, Stripe, Figma" maxlength="100" autocomplete="off">
      </label>
      <label>Área de integração <select data-category>${options(categories)}</select></label>
      <label>Autenticação <select data-auth-type>${options(authTypes)}</select></label>
    </div>
    <div class="integration-catalog-content">
      <p class="integration-catalog-status" role="status" data-catalog-status></p>
      <p class="integration-catalog-setup" data-catalog-setup hidden></p>
      <div class="integration-catalog-grid" data-results aria-label="Ferramentas" tabindex="-1"></div>
      <div class="integration-catalog-footer">
        <button class="btn btn-secondary" type="button" data-retry hidden>Tentar novamente</button>
        <button class="btn btn-secondary" type="button" data-more hidden>Carregar mais</button>
      </div>
    </div>`;

  const search = body.querySelector('[data-search]');
  const category = body.querySelector('[data-category]');
  const authType = body.querySelector('[data-auth-type]');
  const status = body.querySelector('[data-catalog-status]');
  const setup = body.querySelector('[data-catalog-setup]');
  const results = body.querySelector('[data-results]');
  const retry = body.querySelector('[data-retry]');
  const more = body.querySelector('[data-more]');
  const doc = root.ownerDocument;
  const items = new Map();
  const usedCursors = new Set();
  let cursor = null;
  let setupState;
  let catalogWritable = false;
  let disposed = false;
  let epoch = 0;
  let delay;
  let loading = false;
  let error = '';
  let signature;

  const active = () => !disposed && root.isConnected;
  if (selectedToolkit) {
    search.value = selectedToolkit;
    body.querySelector('.integration-catalog-controls').hidden = true;
  }
  const focusFallback = () => (selectedToolkit ? results : search).focus();

  function cardState(item, current, writable) {
    const requiresSetup = setupState === 'required' || item.setup_required === true || current?.setup_required === true;
    const suggested = item.suggested === true || setupState === 'required';
    const showConnection = ['connected', 'connecting'].includes(current?.state);
    const connect = writable && setupState === 'ready' && !requiresSetup && !suggested &&
      !showConnection && item.can_connect === true && (!current || current.can_connect === true);
    const selected = {...item, ...current, can_connect: connect, setup_required: requiresSetup};
    return {requiresSetup, suggested, showConnection, connect, selected};
  }

  function renderCard(item, card, writable, advanced, open) {
    const {requiresSetup, suggested, showConnection, connect, selected} = card;
    const id = esc(item.id);
    const name = esc(selected.name);
    const methods = authMethods(item);
    const tags = [...new Set([...values(item.categories), item.category])]
      .filter(value => value !== 'all' && Object.hasOwn(categories, value))
      .map(value => categories[value]).concat(methods.map(value => authTypes[value]));
    const keyOnly = methods.includes('api_key') &&
      !values(item.managed_auth_schemes).some(scheme => oauthSchemes.includes(scheme));
    const verified = selected.state === 'connected' && (selected.account == null ||
      selected.account?.state === 'verified' && selected.account?.verified === true);
    let stateLabel = '';
    if (showConnection) {
      stateLabel = verified ? 'Conta autorizada' : selected.state === 'connecting' ?
        'Aguardando autorização' : 'Estado não confirmado';
    } else if (suggested) stateLabel = setupState === 'required' ? '' : 'Sugestão';
    else if (requiresSetup) stateLabel = 'Ativação necessária';
    else if (!connect && writable) stateLabel = 'Autorização indisponível';

    const button = (action, label, style = 'secondary') =>
      `<button class="btn btn-${style}" type="button" data-catalog-action="${action}" data-item="${id}" data-catalog-focus="${action}:${id}" aria-label="${action === 'connect' ? 'Conectar' : label} ${name}">${label}</button>`;
    let actions = '';
    if (showConnection && typeof onViewConnection === 'function') actions = button('connection', 'Ver conexão');
    else if (connect) actions = button('connect', keyOnly ? 'Gerar link para chave' : 'Conectar conta', 'primary');
    else if (writable && typeof onHelp === 'function') actions = button('help', 'Pedir ajuda ao Steve');
    const showAdvanced = writable && advanced && !connect && !showConnection && typeof onAdvanced === 'function';

    return `<article class="integration-catalog-card" data-catalog-item="${id}">
      <div class="integration-catalog-service">
        <span class="integration-catalog-icon" aria-hidden="true">${renderIntegrationBrand(item)}</span>
        <div><h4>${name}</h4>${stateLabel ? `<p class="integration-catalog-state" data-verified="${verified}">${stateLabel}</p>` : ''}</div>
      </div>
      ${typeof item.description === 'string' && item.description ? `<p class="integration-catalog-description">${esc(item.description)}</p>` : ''}
      ${tags.length ? `<ul class="integration-catalog-tags">${tags.map(tag => `<li>${tag}</li>`).join('')}</ul>` : ''}
      ${actions ? `<div class="integration-catalog-actions">${actions}</div>` : ''}
      ${showAdvanced ? `<details data-catalog-advanced="${id}" ${open ? 'open' : ''}>
        <summary data-catalog-focus="advanced:${id}">Configuração avançada</summary>
        <div class="integration-catalog-actions">${button('api', 'Configurar por API ou token')}${button('oauth2', 'Configurar aplicativo OAuth próprio')}</div>
      </details>` : ''}
    </article>`;
  }

  function render() {
    if (!active()) return;
    const current = new Map(getRows().map(row => [row.id, row]));
    const writable = catalogWritable && canWrite();
    const advanced = hasAdvanced();
    const visible = [...items.values()].filter(item => authType.value === 'all' || authMethods(item).includes(authType.value));
    const cards = visible.map(item => [item, cardState(item, current.get(item.id), writable)]);
    const stamp = JSON.stringify([writable, advanced, setupState, cards.map(([item, {selected, ...state}]) =>
      [item, state, selected.name, selected.state, selected.account?.state, selected.account?.verified, selected.account == null])]);
    if (stamp !== signature) {
      signature = stamp;
      const focus = results.contains(doc.activeElement) && doc.activeElement.dataset.catalogFocus;
      const scrollTop = body.scrollTop;
      const expanded = new Set([...results.querySelectorAll('[data-catalog-advanced][open]')]
        .map(detail => detail.dataset.catalogAdvanced));
      results.innerHTML = cards.map(([item, card]) => renderCard(item, card, writable, advanced, expanded.has(item.id))).join('');
      body.scrollTop = scrollTop;
      if (focus) {
        const replacement = [...results.querySelectorAll('[data-catalog-focus]')]
          .find(control => control.dataset.catalogFocus === focus);
        if (replacement) replacement.focus({preventScroll: true});
        else focusFallback();
      }
    }
    const count = visible.length;
    const countLabel = count === 1 ? '1 ferramenta exibida' : `${count} ferramentas exibidas`;
    const moreMessage = selectedToolkit ? 'Carregue mais resultados para continuar a busca.' :
      'Nenhuma ferramenta carregada usa esse método. Busque em mais resultados.';
    const message = error || (loading ? (items.size ? 'Buscando mais ferramentas…' : 'Buscando ferramentas…') :
      count ? countLabel : cursor ? moreMessage :
      selectedToolkit ? 'Esta ferramenta não está disponível no catálogo deste agente.' :
      'Nenhuma ferramenta encontrada. Altere a busca ou os filtros.');
    if (status.textContent !== message) status.textContent = message;
    results.setAttribute('aria-busy', String(loading));
    setup.hidden = setupState !== 'required';
    setup.textContent = setup.hidden ? '' : `Sugestões de ferramentas. ${setupMessage}`;
    retry.hidden = !error || !!cursor;
    more.hidden = !cursor;
    more.setAttribute('aria-disabled', String(loading));
    more.textContent = error && cursor ? 'Tentar carregar mais' : 'Carregar mais';
  }

  async function load(ticket, append = false) {
    const pageCursor = append ? cursor : null;
    const added = new Set();
    const params = new URLSearchParams();
    const query = search.value.trim();
    if (query) params.set('query', query);
    if (category.value !== 'all') params.set('category', category.value);
    if (pageCursor) params.set('cursor', pageCursor);
    loading = true;
    error = '';
    render();
    try {
      const result = await api(url('/catalog' + (params.size ? '?' + params : '')));
      if (!active() || ticket !== epoch) return;
      if (result?.organization_id !== organizationId || result?.agent_id !== agentId ||
        result?.profile_id !== profileId || !Array.isArray(result.items)) throw new Error('Invalid catalog scope');
      if (pageCursor) usedCursors.add(pageCursor);
      for (const item of result.items) {
        if (!validItem(item) || selectedToolkit && item.id !== selectedToolkit) continue;
        if (!items.has(item.id)) added.add(item.id);
        items.set(item.id, item);
      }
      setupState = result.connection_setup?.state;
      catalogWritable = result.read_only !== true;
      cursor = typeof result.next_cursor === 'string' && result.next_cursor &&
        !usedCursors.has(result.next_cursor) ? result.next_cursor : null;
    } catch (cause) {
      if (!active() || ticket !== epoch) return;
      if (cause?.status === 401) {
        catalogWritable = false;
        cursor = null;
        error = 'Sua sessão expirou. Entre novamente.';
        onSessionExpired();
        return;
      }
      if (cause?.status === 403) catalogWritable = false;
      error = append ? 'Não foi possível carregar mais ferramentas. Tente novamente.' :
        'Não foi possível consultar as ferramentas. Tente novamente.';
    } finally {
      if (active() && ticket === epoch) {
        const focused = doc.activeElement;
        loading = false;
        render();
        if (focused === more && !error) {
          const newCard = [...results.children].find(card => added.has(card.dataset.catalogItem));
          if (newCard) {
            newCard.tabIndex = -1;
            (newCard.querySelector('[data-catalog-focus]') || newCard).focus();
          } else if (more.hidden) {
            const previous = results.lastElementChild?.querySelector('[data-catalog-focus]');
            if (previous) previous.focus();
            else focusFallback();
          }
        } else if (focused === retry && retry.hidden) {
          focusFallback();
        }
      }
    }
  }

  function restart(debounce = false) {
    clearTimeout(delay);
    const ticket = ++epoch;
    items.clear();
    usedCursors.clear();
    cursor = null;
    setupState = undefined;
    catalogWritable = false;
    body.scrollTop = 0;
    if (debounce) {
      loading = true;
      error = '';
      render();
      delay = setTimeout(() => void load(ticket), 250);
    } else void load(ticket);
  }

  function selectAction(event) {
    const control = event.target.closest('[data-catalog-action]');
    if (!active() || !control || !results.contains(control)) return;
    const item = items.get(control.dataset.item);
    if (!item) return;
    const writable = catalogWritable && canWrite();
    const card = cardState(item, getRows().find(row => row.id === item.id), writable);
    switch (control.dataset.catalogAction) {
      case 'connect':
        if (card.connect) onConnect(card.selected);
        break;
      case 'connection':
        if (card.showConnection) onViewConnection?.(card.selected);
        break;
      case 'help':
        if (writable && !card.connect && !card.showConnection) onHelp?.(card.selected);
        break;
      case 'api':
      case 'oauth2':
        if (writable && hasAdvanced() && !card.connect && !card.showConnection) onAdvanced?.(card.selected, control.dataset.catalogAction);
        break;
    }
    render();
  }

  const onSearch = () => restart(true);
  const onCategory = () => restart();
  const onMore = () => { if (cursor && !loading) void load(++epoch, true); };
  const onRetry = () => { if (!loading) void load(++epoch); };
  search.addEventListener('input', onSearch);
  category.addEventListener('change', onCategory);
  authType.addEventListener('change', render);
  more.addEventListener('click', onMore);
  retry.addEventListener('click', onRetry);
  results.addEventListener('click', selectAction);
  focusFallback();
  restart();

  return {
    refresh: render,
    destroy() {
      disposed = true;
      clearTimeout(delay);
      search.removeEventListener('input', onSearch);
      category.removeEventListener('change', onCategory);
      authType.removeEventListener('change', render);
      more.removeEventListener('click', onMore);
      retry.removeEventListener('click', onRetry);
      results.removeEventListener('click', selectAction);
      body.replaceChildren();
    },
  };
}
