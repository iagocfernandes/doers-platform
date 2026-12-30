import {anyOf, coverNames, coverOf, emojiIn, iconOf, pageEmojis} from './workspace-appearance.js';
import {fitImage, pickImage} from './workspace-images.js';

/** The top of a page: its cover, its icon and the controls that change them.
 *  `mark(page)` draws an icon, `dress(entry, changes)` saves a change and `upload(pageId, file, onProgress)` keeps an image with the page. */
export function createPageHead({host, el, button, menus, images, mark, dress, upload, say}) {
  const doc = host.ownerDocument;
  const cover = el('div', 'workspace-pages__cover'), icon = el('div'), controls = el('div', 'workspace-pages__controls');
  let entry = null, article = null, edit = false, drawn = '', sending = null, placing = null;

  async function send(kind) {
    const target = entry, picked = await pickImage(host);
    if (!picked || entry !== target) return;
    const url = doc.defaultView.URL.createObjectURL(picked), mine = sending = {kind, url, progress: 0};
    render();
    try {
      const file = await fitImage(picked, {side: kind === 'icon' ? 280 : 1600, doc});
      const {id} = await upload(target.form.id, file, progress => {
        mine.progress = progress;
        const note = cover.querySelector('.workspace-pages__sending') || icon.querySelector('.workspace-pages__sending');
        if (sending === mine && note) note.textContent = `Enviando… ${progress}%`;
      });
      images.put(id, file);
      if (sending === mine) sending = null;
      dress(target, kind === 'icon' ? {icon_file: id} : {cover_file: id, cover_y: 50});
    } catch (error) {
      if (error?.name !== 'AbortError') say(error?.message || 'Não deu para enviar a imagem. Tente de novo.');
    } finally {
      doc.defaultView.URL.revokeObjectURL(url);
      if (sending === mine) sending = null;
      if (entry === target) render();
    }
  }

  /** The choice of an icon, from the top of the page or from the menu of any page. `change` saves it and `sendImage` asks for a file. */
  function chooseIcon(opener, {appearance, change, sendImage, align, returnTo}) {
    const pick = emoji => change({emoji});
    const cells = found => ({columns: 9, grid: found.map(([emoji, words]) => ({label: words, text: emoji, run: () => pick(emoji)}))});
    const plain = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const items = query => {
      const typed = emojiIn(query), found = pageEmojis.filter(([, words]) => plain(words).includes(plain(query.trim())));
      if (typed) return [{label: 'Usar ' + typed, glyph: 'smile', run: () => pick(typed)}];
      return [...(found.length ? [cells(found)] : []), ...(query ? [] : [
        {line: true},
        {label: 'Enviar imagem', glyph: 'image', run: sendImage},
        {label: 'Sortear um ícone', glyph: 'smile', run: () => pick(anyOf(pageEmojis)[0])},
        ...(iconOf(appearance) ? [{label: 'Remover ícone', glyph: 'trash', danger: true, run: () => pick(null)}] : []),
      ])];
    };
    menus.open(opener, {
      label: 'Ícone da página', find: 'Buscar ou colar um emoji…', width: 350, items: items(''), onQuery: items, chosen: true, align, returnTo,
    });
  }

  function openIcons(opener, {align, returnTo = () => icon.querySelector('button') || controls.querySelector('button')} = {}) {
    const target = entry;
    chooseIcon(opener, {appearance: target.form.appearance, align, returnTo, change: changes => dress(target, changes),
      sendImage: () => {if (entry === target) void send('icon');}});
  }

  function openCovers(opener) {
    menus.open(opener, {
      label: 'Capa da página', width: 360, align: 'end', returnTo: () => cover.querySelector('button'),
      items: [
        {label: 'Enviar imagem', glyph: 'image', run: () => void send('cover')},
        {heading: 'Cores e texturas'},
        {columns: 4, grid: coverNames.map(([name, label]) => ({label: 'Capa ' + label, cover: name, run: () => dress(entry, {cover: name})}))},
      ],
    });
  }

  // Without a mouse, the first tap on the cover only brings its buttons into sight, wherever it falls; a tap elsewhere puts them away.
  const wake = event => {
    const mouse = event.pointerType === 'mouse' && doc.defaultView.matchMedia('(hover: hover)').matches;
    if (mouse || !event.pointerType || placing || !cover.querySelector(':scope > div')) return;
    if (cover.classList.contains('is-awake') && event.target.closest('button')) return;
    event.preventDefault();
    event.stopPropagation();
    if (!cover.classList.toggle('is-awake')) return;
    const away = next => {
      if (cover.contains(next.target) && cover.isConnected) return;
      cover.classList.remove('is-awake');
      doc.removeEventListener('pointerdown', away, true);
    };
    doc.addEventListener('pointerdown', away, true);
  };
  cover.addEventListener('click', wake, true);

  /** A tall image shows the part the person drags into sight, or finds with the arrows. */
  function place() {
    const image = cover.querySelector('img'), {y} = coverOf(entry.form.appearance);
    if (!image) return;
    placing = {from: y, y};
    const show = next => {
      placing.y = Math.max(0, Math.min(100, Math.round(next)));
      image.style.objectPosition = `50% ${placing.y}%`;
    };
    const finish = keep => {
      const {from, y: chosen} = placing;
      placing = null;
      drawn = '';
      if (keep && chosen !== from) dress(entry, {cover_file: entry.form.appearance.cover_file, cover_y: chosen});
      render();
      cover.querySelector('button')?.focus({preventScroll: true});
    };
    const tools = el('div', 'is-placing'), save = button('Salvar posição', () => finish(true));
    tools.append(save, button('Cancelar', () => finish(false)));
    cover.querySelector(':scope > div').replaceWith(tools);
    const hint = el('p', 'workspace-pages__cover-hint', 'Arraste a imagem para reposicionar');
    cover.append(hint);
    cover.classList.add('is-placing');
    image.addEventListener('pointerdown', event => {
      if (!placing || event.button !== 0) return;
      event.preventDefault();
      const start = event.clientY, before = placing.y, box = cover.getBoundingClientRect();
      const spare = Math.max(1, image.naturalHeight * Math.max(box.width / image.naturalWidth, box.height / image.naturalHeight) - box.height);
      image.setPointerCapture(event.pointerId);
      const move = each => show(before - (each.clientY - start) / spare * 100);
      image.addEventListener('pointermove', move);
      image.addEventListener('lostpointercapture', () => image.removeEventListener('pointermove', move), {once: true});
    });
    tools.addEventListener('keydown', event => {
      const step = {ArrowUp: -5, ArrowDown: 5}[event.key];
      if (step) show(placing.y + step);
      else if (event.key === 'Escape') finish(false);
      else return;
      event.preventDefault();
      event.stopPropagation();
    });
    save.focus({preventScroll: true});
  }

  function render() {
    if (!entry || placing) return;
    const {appearance} = entry.form, now = JSON.stringify([appearance, edit, sending && sending.kind]);
    if (drawn === now) return;
    drawn = now;
    const known = coverOf(appearance), sent = sending?.kind === 'cover' ? sending : null, wears = sending?.kind === 'icon' || iconOf(appearance);
    article.classList.toggle('has-icon', Boolean(wears));
    article.classList.toggle('has-cover', Boolean(known || sent));

    icon.replaceChildren();
    if (wears) {
      let picture = null;
      if (sending?.kind === 'icon') {
        picture = el('span', 'workspace-page-icon');
        const image = el('img', 'ws-image is-ready');
        image.src = sending.url;
        image.alt = '';
        picture.append(image, el('span', 'workspace-pages__sending', 'Enviando…'));
      } else picture = mark(entry.form);
      const frame = edit && !sending ? button('Trocar ícone', () => openIcons(frame), {iconOnly: true, className: 'workspace-pages__title-icon'}) : el('span', 'workspace-pages__title-icon');
      if (frame.type) frame.setAttribute('aria-haspopup', 'dialog');
      frame.append(picture);
      icon.append(frame);
    }

    cover.hidden = !known && !sent;
    cover.classList.remove('is-placing');
    cover.classList.toggle('has-image', Boolean(sent || known?.file));
    delete cover.dataset.cover;
    cover.replaceChildren();
    if (sent) {
      const image = el('img', 'ws-image is-ready');
      image.src = sent.url;
      image.alt = '';
      const note = el('p', 'workspace-pages__sending', `Enviando… ${sent.progress}%`);
      note.setAttribute('role', 'status');
      cover.append(image, note);
    } else if (known?.file) {
      const image = images.draw(doc, entry.form.id, known.file, {soon: true});
      image.style.objectPosition = `50% ${known.y}%`;
      cover.append(image);
    } else if (known) cover.dataset.cover = known.name;
    if (known && edit && !sent) {
      const tools = el('div'), change = button('Trocar capa', () => openCovers(change));
      change.setAttribute('aria-haspopup', 'menu');
      tools.append(change, ...(known.file ? [button('Reposicionar', place)] : []), button('Remover', () => {
        dress(entry, {cover: null});
        controls.querySelector('button:last-child')?.focus({preventScroll: true});
      }));
      cover.append(tools);
    }

    controls.replaceChildren();
    controls.hidden = !edit;
    if (!edit) return;
    if (!wears) controls.append(button('Adicionar ícone', () => {
      dress(entry, {emoji: anyOf(pageEmojis)[0]});
      const first = icon.querySelector('button');
      first?.focus({preventScroll: true});
      if (first) openIcons(first);
    }, {glyph: 'smile'}));
    if (!known && !sent) controls.append(button('Adicionar capa', () => {
      dress(entry, {cover: anyOf(coverNames)[0]});
      cover.querySelector('button')?.focus({preventScroll: true});
    }, {glyph: 'image'}));
  }

  return {
    cover, icon, controls, chooseIcon, openIcons,
    /** Dresses this article with what the page wears now. */
    render(next, target = article, canEdit = edit) {
      if (next !== entry || target !== article) Object.assign(cover, {hidden: true}).replaceChildren();
      if (next !== entry || target !== article || canEdit !== edit) drawn = '';
      if (next !== entry) sending = placing = null;
      [entry, article, edit] = [next, target, canEdit];
      render();
    },
    leave() {
      entry = article = sending = placing = null;
      drawn = '';
    },
  };
}
