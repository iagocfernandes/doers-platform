const dayFormat = new Intl.DateTimeFormat('sv-SE', {timeZone: 'America/Sao_Paulo', dateStyle: 'short'});
const monthLabel = new Intl.DateTimeFormat('pt-BR', {timeZone: 'UTC', year: 'numeric', month: 'long'});

export function workspaceCalendar(doc, rows, {dateOf, renderRecord, month, onMonthChange}) {
  const element = (tag, className, text = '') => {
    const node = doc.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  };
  const dates = new Map();
  for (const row of rows) {
    const value = dateOf(row);
    let day = '';
    if (typeof value === 'string') {
      if (/^\d{4}-\d{2}-\d{2}$/.test(value)) day = value;
      else if (!Number.isNaN(Date.parse(value))) day = dayFormat.format(new Date(value));
    }
    if (!dates.has(day)) dates.set(day, []);
    dates.get(day).push(row);
  }
  let current = month || new Date(dayFormat.format(new Date()).slice(0, 7) + '-01T12:00:00Z');
  const calendar = element('section', 'workspace-calendar');
  calendar.setAttribute('aria-label', 'Calendário');
  const toolbar = element('div', 'workspace-db__calendar-head');
  const title = element('h2', '');
  title.setAttribute('aria-live', 'polite');
  const nav = (step, label, glyph) => {
    const button = element('button', 'workspace-db__button', glyph);
    button.type = 'button';
    button.setAttribute('aria-label', label);
    button.dataset[step < 0 ? 'prevMonth' : 'nextMonth'] = '';
    button.addEventListener('click', () => {
      current = new Date(Date.UTC(current.getUTCFullYear(), current.getUTCMonth() + step, 1, 12));
      onMonthChange?.(current);
      paint();
    });
    return button;
  };
  toolbar.append(nav(-1, 'Mês anterior', '‹'), title, nav(1, 'Próximo mês', '›'));
  const viewport = element('div', 'workspace-db__scroll'), grid = element('div', 'workspace-db__calendar-grid');
  viewport.append(grid);
  calendar.append(toolbar, viewport);
  function paint() {
    title.textContent = monthLabel.format(current);
    grid.replaceChildren();
    for (const label of ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']) grid.append(element('div', 'workspace-db__weekday', label));
    const first = (current.getUTCDay() + 6) % 7;
    const days = new Date(Date.UTC(current.getUTCFullYear(), current.getUTCMonth() + 1, 0)).getUTCDate();
    const total = Math.ceil((first + days) / 7) * 7;
    for (let i = 0; i < total; i++) {
      const cell = element('div', 'workspace-db__calendar-cell');
      const day = i - first + 1;
      if (day >= 1 && day <= days) {
        const date = current.toISOString().slice(0, 8) + String(day).padStart(2, '0');
        const time = element('time', '', String(day));
        time.dateTime = date;
        cell.append(time);
        for (const row of dates.get(date) || []) cell.append(renderRecord(row));
      }
      grid.append(cell);
    }
  }
  paint();
  if (dates.has('')) {
    const undated = element('section', 'workspace-db__undated');
    undated.append(element('h3', '', 'Sem data'));
    for (const row of dates.get('')) undated.append(renderRecord(row));
    calendar.append(undated);
  }
  return calendar;
}
