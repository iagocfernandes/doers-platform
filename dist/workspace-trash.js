const kinds = {page: 'Página', record: 'Registro', database: 'Base', view: 'Visão'};
const plain = text => String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

export function since(value) {
  const minutes = Math.floor((Date.now() - Date.parse(value)) / 60000);
  if (!Number.isFinite(minutes) || minutes < 1) return 'agora';
  if (minutes < 60) return `há ${minutes} min`;
  if (minutes < 1440) return `há ${Math.floor(minutes / 60)} h`;
  const days = Math.floor(minutes / 1440);
  return days === 1 ? 'ontem' : days < 30 ? `há ${days} dias` : 'em ' + new Date(value).toLocaleDateString('pt-BR', {day: 'numeric', month: 'short'});
}

/** What was thrown away, with the way back. Nothing here is erased for good. `restore(item)` brings one back. */
export function openTrash(opener, {menus, el, button, request, people, actorId, mark, restore, message, readOnly}) {
  const panel = el('div', 'ws-trash'), find = el('input'), rows = el('ul'), status = el('p', 'ws-trash__status', 'Abrindo a lixeira…');
  status.setAttribute('role', 'status');
  find.type = 'search';
  find.placeholder = 'Buscar na lixeira';
  find.setAttribute('aria-label', 'Buscar na lixeira');
  find.setAttribute('autofocus', '');
  find.addEventListener('input', () => draw());
  panel.append(find, status, rows);
  menus.open(opener, {label: 'Lixeira', content: panel, width: 380});
  let items = null, members = [];

  function draw() {
    const wanted = plain(find.value).trim(), shown = items.filter(item => plain(item.title + ' ' + (item.database || '')).includes(wanted));
    status.hidden = shown.length > 0;
    status.textContent = items.length ? 'Nada com esse nome.' : 'A lixeira está vazia. O que for excluído fica aqui, com volta.';
    rows.replaceChildren(...shown.map(item => {
      const row = el('li'), text = el('div'), who = item.deleted_by === actorId ? 'você' : members.find(person => person.id === item.deleted_by)?.name;
      const place = item.database ? `${kinds[item.kind]} de ${item.database}` : kinds[item.kind];
      const inside = item.pages ? item.pages === 1 ? 'com 1 página dentro' : `com ${item.pages} páginas dentro` : '';
      text.append(el('span', '', item.title), el('small', '', [place, inside, `excluíd${['page', 'database', 'view'].includes(item.kind) ? 'a' : 'o'} ${since(item.deleted_at)}${who ? ' por ' + who : ''}`].filter(Boolean).join(' · ')));
      row.append(mark(item), text);
      if (item.can_edit && !readOnly) {
        const control = button('Restaurar ' + item.title, async () => {
          control.disabled = true;
          try {
            await restore(item);
            items = items.filter(each => each !== item);
            if (!panel.isConnected) return;
            draw();
            (rows.querySelector('button') || find).focus({preventScroll: true});
          } catch (error) {
            control.disabled = false;
            status.hidden = false;
            status.textContent = message(error, 'Não deu para restaurar agora. Tente de novo.');
          }
          menus.settle();
        }, {glyph: 'undo', iconOnly: true});
        control.title = 'Restaurar';
        row.append(control);
      }
      return row;
    }));
    menus.settle();
  }

  void (async () => {
    try {
      const [found, known] = await Promise.all([request('/workspace/trash'), Promise.resolve(people()).catch(() => [])]);
      if (!panel.isConnected) return;
      items = Array.isArray(found?.items) ? found.items : [];
      members = Array.isArray(known) ? known : [];
      draw();
    } catch (error) {
      if (panel.isConnected) status.textContent = message(error, 'Não deu para abrir a lixeira. Feche e tente de novo.');
    }
  })();
}
