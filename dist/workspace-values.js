import {icon} from './ui.js';

const list = value => Array.isArray(value) ? value : [];
const plain = text => String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const pad = value => String(value).padStart(2, '0');
const zone = new Intl.DateTimeFormat('sv-SE', {timeZone: 'America/Sao_Paulo', dateStyle: 'short'});
const shortDate = new Intl.DateTimeFormat('pt-BR', {dateStyle: 'short', timeZone: 'UTC'});
const longDate = new Intl.DateTimeFormat('pt-BR', {dateStyle: 'full', timeZone: 'UTC'});
const monthName = new Intl.DateTimeFormat('pt-BR', {month: 'long', year: 'numeric', timeZone: 'UTC'});
const numbers = new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 20});
const tones = ['green', 'amber', 'blue', 'lavender', 'pink', 'peach', 'gray'];

export const propertyTypes = [
  ['text', 'Texto', 'textLines'], ['number', 'Número', 'number'], ['select', 'Seleção', 'selectProperty'], ['multi_select', 'Seleção múltipla', 'list'],
  ['date', 'Data', 'calendar'], ['checkbox', 'Caixa de seleção', 'typeTask'], ['relation', 'Relação', 'external'], ['url', 'Link', 'link'],
  ['email', 'E-mail', 'mail'], ['phone_number', 'Telefone', 'phone'],
];
export const typeGlyph = type => propertyTypes.find(([id]) => id === type)?.[2] || 'textLines';
/** A property that says where something is gets a dot, as a state does elsewhere in the panel. */
const isState = property => property.type === 'select' && /^(status|estado|situacao|etapa|fase|andamento)$/.test(plain(property.name).trim());
export const toneOfOption = (property, value) => {
  const index = list(property.options).indexOf(value);
  return index < 0 ? 'gray' : tones[index % tones.length];
};

/** The civil day of a date or of an instant, in the time of the company. */
export function dayOf(value) {
  if (typeof value !== 'string') return '';
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const at = new Date(value);
  return Number.isNaN(at.getTime()) ? '' : zone.format(at);
}
const dayText = day => shortDate.format(new Date(day + 'T12:00:00Z'));

/** The value in words, for what is not drawn: groups, labels, searches. */
export function valueText(property, value, titles = {}) {
  if (value === null || value === undefined || value === '') return '';
  if (property.type === 'relation') return list(value).map(id => titles?.[id] || 'Registro vinculado').join(', ');
  if (property.type === 'checkbox') return value ? 'Sim' : 'Não';
  if (property.type === 'date') return dayOf(value) && dayText(dayOf(value));
  if (property.type === 'number') return typeof value === 'number' ? numbers.format(value) : String(value);
  return Array.isArray(value) ? value.join(', ') : String(value);
}

/** What was typed, as it is kept, or an error in words. */
export function readTyped(type, typed) {
  const text = typed.trim();
  if (!text) return null;
  if (type === 'number') {
    const number = Number(text.includes(',') ? text.replaceAll('.', '').replace(',', '.') : text);
    if (!Number.isFinite(number)) throw Error('Escreva só o número.');
    return number;
  }
  if (type === 'url') {
    const address = /^[a-z][a-z\d+.-]*:/i.test(text) ? text : 'https://' + text;
    let url;
    try {url = new URL(address);} catch {}
    if (!url || !/^https?:$/.test(url.protocol) || /\s/.test(address) || !url.hostname.includes('.')) throw Error('Confira o endereço.');
    return address;
  }
  if (type === 'email' && !/^[^@\s]+@[^@\s]+$/.test(text)) throw Error('Confira o e-mail.');
  return text;
}

/** How each kind of value looks and how it changes where it is.
 *  `saveOptions(property, options)` adds an option to the property, and `recordsOf(databaseId)` gives the records a relation may point to. */
export function createValues({host, el, button, menus, saveOptions = null, recordsOf, openRecord = null}) {
  const doc = host.ownerDocument, win = doc.defaultView;
  let writing = null;

  function tag(property, value) {
    const node = el('span', 'ws-tag', value);
    node.dataset.tone = toneOfOption(property, value);
    node.classList.toggle('is-state', isState(property));
    return node;
  }

  /** The value drawn, or null when there is none. With `still`, a link is only text: the cell around it is what is pressed. */
  function draw(property, value, {titles = {}, still = false} = {}) {
    if (property.type === 'checkbox') {
      const box = el('span', 'ws-check');
      box.classList.toggle('is-on', Boolean(value));
      box.setAttribute('role', 'img');
      box.setAttribute('aria-label', value ? 'Sim' : 'Não');
      if (value) box.innerHTML = icon('check');
      return box;
    }
    const text = valueText(property, value, titles);
    if (!text) return null;
    if (['select', 'multi_select'].includes(property.type)) {
      const tags = el('span', 'ws-tags');
      tags.append(...(Array.isArray(value) ? value : [value]).map(each => tag(property, each)));
      return tags;
    }
    if (property.type === 'relation') {
      const links = el('span', 'ws-tags is-relation');
      for (const id of value) {
        const link = el(still || !openRecord ? 'span' : 'button', 'ws-relation');
        link.innerHTML = icon('document');
        link.append(el('span', '', titles?.[id] || 'Registro vinculado'));
        if (link.tagName === 'BUTTON') {
          link.type = 'button';
          link.addEventListener('click', event => {
            event.stopPropagation();
            openRecord(id);
          });
        }
        links.append(link);
      }
      return links;
    }
    const address = {url: value, email: 'mailto:' + value, phone_number: 'tel:' + String(value).replace(/[^\d+]/g, '')}[property.type];
    if (address && !still) {
      const link = el('a', 'ws-address', property.type === 'url' ? text.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '') : text);
      link.href = address;
      link.rel = 'noopener noreferrer';
      if (property.type === 'url') link.target = '_blank';
      return link;
    }
    return el('span', 'ws-value', text);
  }

  /** Writing over the place of the value: Enter keeps, Escape gives up, Tab keeps and goes on. */
  function write(anchor, {type, value, label, limit = 2000, start = null, commit, leave = () => {}, select = false}) {
    writing?.keep();
    const field = el('textarea', 'ws-write'), note = el('p', 'ws-write__note'), box = el('div', 'ws-write__box');
    const first = value === null || value === undefined ? '' : type === 'number' ? String(value).replace('.', ',') : String(value);
    let done = false;
    box.setAttribute('popover', 'manual');
    note.setAttribute('role', 'alert');
    field.rows = 1;
    field.value = start ?? first;
    field.maxLength = limit;
    field.setAttribute('aria-label', label);
    field.inputMode = {number: 'decimal', url: 'url', email: 'email', phone_number: 'tel'}[type] || 'text';
    box.append(field, note);
    host.append(box);
    box.showPopover?.();
    const place = () => {
      if (!anchor.isConnected) return finish(false);
      const rect = anchor.getBoundingClientRect(), width = Math.min(Math.max(rect.width, 220), win.innerWidth - 16);
      Object.assign(box.style, {left: Math.max(8, Math.min(rect.left, win.innerWidth - width - 8)) + 'px', top: rect.top + 'px', width: width + 'px', minHeight: rect.height + 'px'});
    };
    function finish(keep, next = '') {
      if (done) return true;
      if (keep) {
        let read;
        try {
          read = type === 'title' ? field.value.trim() || null : readTyped(type, field.value);
        } catch (error) {
          field.setAttribute('aria-invalid', 'true');
          note.textContent = error.message;
          field.focus({preventScroll: true});
          return false;
        }
        done = true;
        close();
        if (field.value.trim() !== first.trim()) commit(read);
      } else {
        done = true;
        close();
      }
      leave(next);
      return true;
    }
    function close() {
      writing = null;
      win.removeEventListener('scroll', place, true);
      win.removeEventListener('resize', place);
      doc.removeEventListener('pointerdown', outside, true);
      box.remove();
    }
    const outside = event => {
      if (!box.contains(event.target) && !finish(true, 'away')) finish(false, 'away');
    };
    field.addEventListener('keydown', event => {
      event.stopPropagation();
      if (event.isComposing) return;
      const next = {Enter: event.shiftKey && type === 'text' ? '' : 'stay', Tab: event.shiftKey ? 'back' : 'on', Escape: 'stay'}[event.key];
      if (!next) return;
      event.preventDefault();
      finish(event.key !== 'Escape', next);
    });
    field.addEventListener('input', () => {
      field.removeAttribute('aria-invalid');
      note.textContent = '';
    });
    doc.addEventListener('pointerdown', outside, true);
    win.addEventListener('scroll', place, true);
    win.addEventListener('resize', place);
    writing = {keep: () => finish(true, 'away') || finish(false, 'away')};
    place();
    field.focus({preventScroll: true});
    if (select) field.select();
    else field.setSelectionRange(field.value.length, field.value.length);
  }

  function pickDate(anchor, {value, label, commit}) {
    const panel = el('div', 'ws-date'), typed = el('input'), head = el('div', 'ws-date__head'), title = el('strong'), days = el('div', 'ws-date__days'), foot = el('div', 'ws-date__foot');
    const today = zone.format(new Date()), chosen = dayOf(value);
    let shown = chosen || today, focused = shown;
    typed.placeholder = 'dd/mm/aaaa';
    typed.inputMode = 'numeric';
    typed.maxLength = 10;
    typed.value = chosen ? dayText(chosen) : '';
    typed.setAttribute('aria-label', label);
    typed.setAttribute('autofocus', '');
    title.setAttribute('aria-live', 'polite');
    days.setAttribute('role', 'group');
    days.setAttribute('aria-label', 'Dias do mês');
    const choose = day => {
      menus.close();
      if (day !== (chosen || null)) commit(day);
    };
    const shift = (day, amount, unit = 'Date') => {
      const at = new Date(day + 'T12:00:00Z');
      if (unit === 'Month') at.setUTCDate(1);
      at['setUTC' + unit](at['getUTC' + unit]() + amount);
      return at.toISOString().slice(0, 10);
    };
    const step = (name, amount, glyph) => {
      const control = button(name, () => {
        shown = shift(shown, amount, 'Month');
        focused = shown;
        paint();
      }, {glyph, iconOnly: true, className: 'workspace-pages__icon-button'});
      control.classList.toggle('is-back', amount < 0);
      return control;
    };
    function paint(focus = false) {
      const first = shown.slice(0, 8) + '01', from = shift(first, -((new Date(first + 'T12:00:00Z').getUTCDay() + 6) % 7));
      title.textContent = monthName.format(new Date(first + 'T12:00:00Z')).replace(/^./, letter => letter.toUpperCase());
      days.replaceChildren(...['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'].map(name => {
        const node = el('span', '', name.slice(0, 1).toUpperCase());
        node.setAttribute('aria-hidden', 'true');
        return node;
      }), ...Array.from({length: 42}, (_, index) => {
        const day = shift(from, index), control = button(String(Number(day.slice(8))), () => choose(day));
        control.dataset.day = day;
        control.tabIndex = day === focused ? 0 : -1;
        control.setAttribute('aria-label', longDate.format(new Date(day + 'T12:00:00Z')));
        control.setAttribute('aria-pressed', String(day === chosen));
        control.classList.toggle('is-out', day.slice(0, 7) !== shown.slice(0, 7));
        control.classList.toggle('is-today', day === today);
        return control;
      }));
      if (focus) days.querySelector(`[data-day="${focused}"]`)?.focus({preventScroll: true});
    }
    days.addEventListener('keydown', event => {
      const move = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7}[event.key], months = {PageUp: -1, PageDown: 1}[event.key];
      if (!move && !months) return;
      event.preventDefault();
      focused = shown = move ? shift(focused, move) : shift(focused, months, 'Month');
      paint(true);
    });
    typed.addEventListener('input', () => {
      const parts = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(typed.value.trim()), day = parts && `${parts[3]}-${pad(parts[2])}-${pad(parts[1])}`;
      typed.removeAttribute('aria-invalid');
      if (day && shift(day.slice(0, 8) + '01', Number(parts[1]) - 1) === day) {
        shown = focused = day;
        paint();
      }
    });
    typed.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        paint(true);
      } else if (event.key === 'Enter') {
        event.preventDefault();
        const text = typed.value.trim();
        if (!text) choose(null);
        else if (text === dayText(focused)) choose(focused);
        else {
          const [, day, month, year] = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text) || [], read = day && `${year}-${pad(month)}-${pad(day)}`;
          if (read === focused) choose(read);
          else typed.setAttribute('aria-invalid', 'true');
        }
      }
    });
    head.append(title, step('Mês anterior', -1, 'chevron'), step('Próximo mês', 1, 'chevron'));
    foot.append(button('Hoje', () => choose(today)));
    if (chosen) foot.append(button('Limpar', () => choose(null)));
    panel.append(typed, head, days, foot);
    menus.open(anchor, {label, content: panel, width: 264});
    paint();
  }

  function pickOption(anchor, {property, value, label, commit}) {
    const many = property.type === 'multi_select';
    let chosen = many ? [...list(value)] : value ? [value] : [], options = [...list(property.options)];
    const toggle = option => {
      if (many) chosen = chosen.includes(option) ? chosen.filter(each => each !== option) : [...chosen, option];
      else chosen = chosen[0] === option ? [] : [option];
      commit(many ? chosen.length ? chosen : null : chosen[0] || null);
    };
    const items = query => {
      const words = plain(query).trim(), found = options.filter(option => plain(option).includes(words)), exact = options.some(option => plain(option) === words);
      return [
        ...found.map(option => ({label: option, tone: toneOfOption({options}, option), checked: chosen.includes(option), stay: many, run: () => toggle(option)})),
        ...(words && !exact && saveOptions ? [{label: `Criar “${query.trim()}”`, glyph: 'plus', stay: many, run: async () => {
          const option = query.trim().slice(0, 160), before = options;
          options = [...options, option];
          if (await saveOptions(property, options)) toggle(option);
          else options = before;
          if (many) menus.refresh();
        }}] : []),
        ...(!many && chosen.length && !words ? [{line: true}, {label: 'Limpar', glyph: 'close', run: () => toggle(chosen[0])}] : []),
      ];
    };
    menus.open(anchor, {label, find: saveOptions ? 'Buscar ou criar opção' : 'Buscar opção', width: Math.max(220, Math.min(320, anchor.getBoundingClientRect().width)), items: items(''), onQuery: items, chosen: true});
  }

  function pickRecords(anchor, {property, value, label, commit}) {
    let chosen = [...list(value)];
    menus.open(anchor, {label, find: 'Vincular um registro', width: 300, async remote(query) {
      const words = plain(query).trim(), rows = await recordsOf(property.target_database_id);
      const known = rows.filter(row => plain(row.title).includes(words));
      return [...known.filter(row => chosen.includes(row.id)), ...known.filter(row => !chosen.includes(row.id))].slice(0, 60).map(row => ({
        label: row.title, glyph: 'document', checked: chosen.includes(row.id), stay: true, run() {
          chosen = chosen.includes(row.id) ? chosen.filter(id => id !== row.id) : [...chosen, row.id];
          commit(chosen.length ? chosen : null, Object.fromEntries(rows.map(each => [each.id, each.title])));
        },
      }));
    }});
  }

  /** Changes one value where it is. `commit(value, titles)` receives null when it was emptied, and `leave` where to go after writing. */
  function edit(anchor, property, value, {label = property.name, commit, leave, start = null}) {
    if (property.type === 'checkbox') commit(!value);
    else if (property.type === 'date') pickDate(anchor, {value, label, commit});
    else if (['select', 'multi_select'].includes(property.type)) pickOption(anchor, {property, value, label, commit});
    else if (property.type === 'relation') pickRecords(anchor, {property, value, label, commit});
    else write(anchor, {type: property.type, value, start, label, commit, leave});
  }

  return {
    draw, edit, write,
    get busy() {return Boolean(writing);},
    /** What is being written is kept. */
    settle: () => writing?.keep(),
  };
}
