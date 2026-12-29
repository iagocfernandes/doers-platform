const list = value => Array.isArray(value) ? value : [];
const names = people => people.length < 4 ? people.join(', ').replace(/, ([^,]*)$/, ' e $1') : `${people.slice(0, 2).join(', ')} e mais ${people.length - 2}`;
const same = (one, other) => JSON.stringify([one && [...one].sort(), 0]) === JSON.stringify([other && [...other].sort(), 0]);

/** Who opens a page or a base. Whoever made it changes that here, and sees who comes in and who goes out before it happens.
 *  `people()` gives the members of the company, and `onChange(result)` comes after the server confirmed. */
export function openShare(opener, {menus, el, button, request, people, actorId, kind, id, address, copy, onChange, message, note = ''}) {
  const panel = el('div', 'ws-share'), body = el('div'), status = el('p', 'ws-share__status', 'Conferindo quem pode abrir…');
  status.setAttribute('role', 'status');
  body.append(status);
  const foot = el('div', 'ws-share__foot'), link = button('Copiar link', async () => {
    if (await copy()) return menus.close();
    const field = el('input');
    field.readOnly = true;
    field.value = address;
    field.setAttribute('aria-label', 'Endereço');
    link.replaceWith(field);
    field.select();
  }, {glyph: 'link'});
  foot.append(link);
  panel.append(el('h2', '', 'Quem pode abrir'), body, foot);
  menus.open(opener, {label: 'Compartilhar', content: panel, width: 336, align: 'end'});

  let now = null, members = [], choice = '', chosen = new Map(), busy = false;
  const nameOf = who => who === actorId ? 'você' : members.find(person => person.id === who)?.name || 'uma pessoa que saiu';
  const everybody = () => members.map(person => person.id);

  /** An audience without who left the company, or no longer edits. */
  const current = access => access && {
    readers: access.readers.filter(who => members.some(({id}) => id === who)),
    editors: access.editors.filter(who => members.some(({id, role}) => id === who && ['owner', 'operator'].includes(role))),
  };

  function wanted() {
    if (choice === 'all') return current(now.limit);
    if (choice === 'me') return {readers: [actorId], editors: [actorId]};
    const readers = [...chosen].filter(([, can]) => can).map(([who]) => who);
    return {readers, editors: readers.filter(who => chosen.get(who) === 'edit')};
  }
  const readersOf = access => access ? access.readers : now.limit ? now.limit.readers : null;

  /** In words, what applying does. */
  function effect() {
    const access = wanted(), before = readersOf(now.access) || everybody(), after = readersOf(access) || everybody();
    if (same(readersOf(now.access), readersOf(access)) && same(now.access?.editors, access?.editors)) return null;
    const come = after.filter(who => !before.includes(who)).map(nameOf), go = before.filter(who => !after.includes(who)).map(nameOf);
    const said = [];
    if (come.length) said.push(`${names(come)} ${come.length > 1 ? 'passam' : 'passa'} a ver.`);
    if (go.length) said.push(`${names(go)} ${go.length > 1 ? 'deixam' : 'deixa'} de ver.`);
    if (!said.length) said.push('Muda quem pode editar.');
    const pages = now.pages + (go.length ? 0 : now.others || 0);
    if (pages) said.push(pages === 1 ? 'A página dentro acompanha.' : `As ${pages} páginas dentro acompanham.`);
    if (go.length && now.others) said.push(now.others === 1 ? 'Uma página de outra pessoa sai daqui e continua com ela.' : `${now.others} páginas de outras pessoas saem daqui e continuam com elas.`);
    return said.join(' ').replace(/^./, letter => letter.toUpperCase());
  }

  function draw() {
    const held = body.contains(body.ownerDocument.activeElement) ? body.ownerDocument.activeElement.dataset.share : null;
    body.replaceChildren();
    if (!now.can_change) {
      const who = readersOf(now.access);
      const text = note || (now.home ? 'A página inicial é de toda a empresa.' : who ? names(who.map(nameOf)).replace(/^./, letter => letter.toUpperCase()) : 'Todos da empresa');
      const line = el('p', 'ws-share__who');
      line.append(el('span', '', text));
      if (!note && !now.home) line.append(el('small', '', 'Quem criou, ou o dono da empresa, pode mudar.'));
      body.append(line);
      return;
    }
    const group = el('div');
    group.setAttribute('role', 'radiogroup');
    group.setAttribute('aria-label', 'Quem pode abrir');
    const inside = now.limit && now.limit.readers.length;
    const options = [
      ['all', 'group', inside ? 'Todos da página acima' : 'Todos da empresa', inside ? names(now.limit.readers.map(nameOf)) : 'Quem edita o Work também pode mudar'],
      ['me', 'lock', 'Só você', 'Ninguém mais encontra'],
      ['some', 'plus', 'Pessoas escolhidas', 'Você diz quem vê e quem edita'],
    ];
    for (const [key, glyph, label, detail] of options) {
      const option = button(label, () => {
        if (busy) return;
        choice = key;
        if (key === 'some' && !chosen.size) for (const who of everybody()) chosen.set(who, who === actorId ? 'edit' : '');
        draw();
      }, {glyph, className: 'ws-share__option'});
      option.dataset.share = key;
      option.setAttribute('role', 'radio');
      option.setAttribute('aria-checked', String(choice === key));
      option.lastElementChild.append(el('small', '', detail));
      group.append(option);
    }
    body.append(group);
    if (choice === 'some') {
      const rows = el('ul', 'ws-share__people');
      for (const person of members.filter(each => !now.limit || now.limit.readers.includes(each.id))) {
        const row = el('li'), select = el('select'), me = person.id === actorId;
        const options = me ? [['edit', 'Pode editar']] : [['', 'Sem acesso'], ['read', 'Pode ver'],
          ...(['owner', 'operator'].includes(person.role) && (!now.limit || now.limit.editors.includes(person.id)) ? [['edit', 'Pode editar']] : [])];
        for (const [value, label] of options) {
          const option = el('option', '', label);
          option.value = value;
          select.append(option);
        }
        select.value = chosen.get(person.id) || '';
        select.disabled = me;
        select.dataset.share = person.id;
        select.setAttribute('aria-label', 'Acesso de ' + person.name);
        select.addEventListener('change', () => {
          chosen.set(person.id, select.value);
          draw();
        });
        const face = el('i', '', (person.name || '?').trim().slice(0, 1).toUpperCase());
        face.setAttribute('aria-hidden', 'true');
        row.append(face, el('span', '', me ? person.name + ' (você)' : person.name), select);
        rows.append(row);
      }
      body.append(rows);
    }
    const said = effect();
    if (said) {
      const line = el('div', 'ws-share__effect'), text = el('p', '', said);
      text.setAttribute('role', 'status');
      const apply = button(busy ? 'Aplicando…' : 'Aplicar', () => void save(), {className: 'workspace-pages__primary'});
      apply.dataset.share = 'apply';
      apply.disabled = busy;
      line.append(text, apply);
      body.append(line);
    }
    if (held) body.querySelector(`[data-share="${held}"]`)?.focus({preventScroll: true});
    menus.settle();
  }

  async function save() {
    if (busy) return;
    busy = true;
    draw();
    try {
      now = await request('/workspace/access', {method: 'POST', body: {kind, id, access: wanted()}});
      busy = false;
      begin();
      draw();
      onChange(now);
    } catch (error) {
      busy = false;
      if (!panel.isConnected) return;
      draw();
      const alert = el('p', 'ws-share__error', message(error, 'Não deu para mudar agora. Tente de novo.'));
      alert.setAttribute('role', 'alert');
      body.append(alert);
      menus.settle();
    }
  }

  function begin() {
    const {access} = now;
    choice = !access || now.limit && same(current(access).readers, current(now.limit).readers) && same(current(access).editors, current(now.limit).editors) ? 'all' : access.readers.length === 1 && access.readers[0] === actorId ? 'me' : 'some';
    chosen = new Map(everybody().map(who => [who, access?.editors.includes(who) ? 'edit' : access?.readers.includes(who) ? 'read' : !access && who === actorId ? 'edit' : '']));
  }

  void (async () => {
    try {
      [now, members] = await Promise.all([request(`/workspace/access/${kind}/${id}`), Promise.resolve(people()).then(list)]);
      if (!panel.isConnected) return;
      begin();
      draw();
      body.querySelector('[aria-checked="true"]')?.focus({preventScroll: true});
    } catch (error) {
      if (panel.isConnected) status.textContent = message(error, 'Não deu para conferir quem pode abrir. Feche e tente de novo.');
    }
  })();
}
