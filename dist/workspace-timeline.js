const dayFormat = new Intl.DateTimeFormat('sv-SE', {timeZone: 'America/Sao_Paulo', dateStyle: 'short'});
const monthFormat = new Intl.DateTimeFormat('pt-BR', {timeZone: 'UTC', month: 'long', year: 'numeric'});
const dateLabel = new Intl.DateTimeFormat('pt-BR', {timeZone: 'UTC', dateStyle: 'short'});
const toDate = day => new Date(`${day}T12:00:00Z`);
const isoDay = date => date.toISOString().slice(0, 10);

function calendarDay(value) {
  if (typeof value !== 'string') return '';
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : dayFormat.format(date);
}

export function workspaceTimeline(doc, rows, {startField, endField, valueOf, recordLabel}) {
  const element = (tag, className, text = '') => {
    const node = doc.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  };
  const root = element('section', 'workspace-timeline');
  root.setAttribute('aria-label', 'Linha do tempo');
  const dated = [], undated = [];
  for (const row of rows) {
    const start = calendarDay(valueOf(row, startField));
    const end = endField ? calendarDay(valueOf(row, endField)) : '';
    const first = start || end;
    if (!first) undated.push(row);
    else dated.push({row, first, last: end >= first ? end : first});
  }
  const today = dayFormat.format(new Date());
  const ordered = dated.map(item => item.first).sort();
  const initial = dated.some(item => item.first.slice(0, 7) <= today.slice(0, 7) && item.last.slice(0, 7) >= today.slice(0, 7))
    ? today : ordered.find(day => day >= today) || ordered.at(-1) || today;
  let month = toDate(initial.slice(0, 7) + '-01');
  const heading = element('div', 'workspace-timeline__head');
  const label = element('h2', 'workspace-timeline__month');
  label.setAttribute('aria-live', 'polite');
  const navigation = element('div', 'workspace-timeline__navigation');
  function move(label, glyph, amount) {
    const control = element('button', 'workspace-timeline__control', glyph);
    control.type = 'button';
    control.setAttribute('aria-label', label);
    control.addEventListener('click', () => {
      month = new Date(Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + amount, 1, 12));
      paint();
    });
    return control;
  }
  navigation.append(move('Mês anterior', '‹', -1), move('Próximo mês', '›', 1));
  heading.append(label, navigation);
  const viewport = element('div', 'workspace-timeline__viewport');
  viewport.tabIndex = 0;
  viewport.setAttribute('role', 'region');
  viewport.setAttribute('aria-label', 'Eixo diário');
  root.append(heading, viewport);
  if (undated.length) {
    const omitted = element('ul', 'workspace-timeline__undated');
    for (const row of undated) {
      const item = element('li', '');
      item.append(recordLabel(row));
      omitted.append(item);
    }
    root.append(element('h3', 'workspace-timeline__undated-title', 'Sem data'), omitted);
  }
  function paint() {
    label.textContent = monthFormat.format(month);
    const first = isoDay(month);
    const last = isoDay(new Date(Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + 1, 0, 12)));
    const days = Number(last.slice(-2));
    const track = element('div', 'workspace-timeline__grid');
    track.style.setProperty('--timeline-days', days);
    track.append(element('span', 'workspace-timeline__day', 'Registro'));
    for (let day = 1; day <= days; day++) {
      const tick = element('time', 'workspace-timeline__day', String(day));
      tick.dateTime = first.slice(0, 8) + String(day).padStart(2, '0');
      track.append(tick);
    }
    const visible = dated.filter(item => item.first <= last && item.last >= first);
    visible.forEach(({row, first: start, last: end}, index) => {
      const rowIndex = index + 2;
      const name = element('div', 'workspace-timeline__record');
      name.style.gridRow = rowIndex;
      name.append(recordLabel(row));
      track.append(name);
      const lane = element('div', 'workspace-timeline__lane');
      lane.style.gridRow = rowIndex;
      track.append(lane);
      const marker = element('div', 'workspace-timeline__marker', start === end ? '◆' : '');
      const firstDay = Number((start < first ? first : start).slice(-2));
      const lastDay = Number((end > last ? last : end).slice(-2));
      marker.style.gridRow = rowIndex;
      marker.style.gridColumn = `${firstDay + 1} / span ${lastDay - firstDay + 1}`;
      marker.title = start === end ? dateLabel.format(toDate(start)) : `${dateLabel.format(toDate(start))} – ${dateLabel.format(toDate(end))}`;
      marker.setAttribute('role', 'img');
      marker.setAttribute('aria-label', `${row.title}: ${marker.title}`);
      track.append(marker);
    });
    viewport.replaceChildren(track);
    if (!visible.length) viewport.append(element('p', 'workspace-timeline__empty', 'Nenhum registro neste mês.'));
  }
  paint();
  return root;
}
