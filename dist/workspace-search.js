const plain = text => String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** The stretch of text that was found, with the words of the search in bold. */
export function marked(doc, text, query) {
  const node = doc.createElement('span'), words = plain(query).split(/\s+/).filter(Boolean);
  // An accent is one letter here and there, so the positions of both texts are the same.
  const simple = [...text].map(letter => plain(letter).slice(0, 1) || letter).join(''), letters = [...text];
  let at = 0;
  while (at < letters.length) {
    const next = words.map(word => [simple.indexOf(word, at), word.length]).filter(([index]) => index >= 0).sort((a, b) => a[0] - b[0] || b[1] - a[1])[0];
    if (!next) break;
    node.append(letters.slice(at, next[0]).join(''));
    const bold = doc.createElement('b');
    bold.textContent = letters.slice(next[0], next[0] + next[1]).join('');
    node.append(bold);
    at = next[0] + next[1];
  }
  node.append(letters.slice(at).join(''));
  return node;
}

/** The search of the workspace: pages, bases and tasks, by their names and by what is written in them. Before anything is typed, what was open lately.
 *  `lately()` and `byName(query)` give items the screen already knows, `open(kind, id)` goes there and `create(title)` starts a page. */
export function openWorkspaceSearch({menus, doc, request, mark, lately, byName, open, create = null}) {
  const win = doc.defaultView, width = Math.min(620, win.innerWidth - 32), left = (win.innerWidth - width) / 2;
  const top = Math.max(16, Math.min(120, win.innerHeight * .12));
  const item = ({kind, id, title, detail = '', text = '', appearance, status}, query = '') => ({
    label: title, detail, mark: mark({kind, id, title, appearance, status}), ...(text && {text: marked(doc, text, query)}),
    run: () => open(kind, id),
  });
  menus.open({left, right: left + width, top, bottom: top}, {
    label: 'Buscar no Work', find: 'Buscar páginas, bases e tarefas', width,
    async remote(typed) {
      const query = typed.trim();
      if (!query) {
        const recent = lately();
        return [...(recent.length ? [{heading: 'Recentes'}, ...recent.map(each => item(each))] : []), ...byName('').map(each => item(each))];
      }
      let found;
      try {
        found = await request('/workspace/search?q=' + encodeURIComponent(query.slice(0, 160)));
      } catch (error) {
        if (error?.status === 401) throw error;
        // Without an answer, the names already on the screen still help.
        return [{heading: 'A busca não respondeu. Só pelos títulos:'}, ...byName(query).map(each => item(each))];
      }
      return [
        ...(Array.isArray(found?.results) ? found.results : []).map(each => item({...each, detail: each.path?.join(' / ') || (each.kind === 'database' ? 'Base' : each.kind === 'task' ? 'Tarefa' : '')}, query)),
        ...(found?.has_more || found?.partial ? [{heading: 'Há mais resultados. Escreva mais palavras.'}] : []),
        ...(create ? [{line: true}, {label: `Criar página “${query}”`, glyph: 'plus', run: () => create(query)}] : []),
      ];
    },
  });
}
